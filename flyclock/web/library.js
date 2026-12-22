// Downloads the fly clips. config.json, made by build_web.py, describes them and holds the settings of the clock's look.

const FRAME_ATTEMPTS = 20, FRAME_RETRY_MS = 50;  // tries to copy a frame of a video, and the wait between them

/**
 * animated = animatePoses(recorded, numPoints, settings)
 * Interpolates recorded poses to the animation frame rate and smooths them in time; the first and last do not change.
 * This is animate_poses of clip_library.py, and a test compares the two.
 * recorded: x and y of each point of each recorded frame, in one Float32Array
 * settings: with framesPerRecorded and motionSmoothing
 * animated: one Float32Array per animation frame, with x and y of each point
 */
export function animatePoses(recorded, numPoints, { framesPerRecorded, motionSmoothing }) {
  const size = 2 * numPoints, numRecorded = recorded.length / size, numFrames = (numRecorded - 1) * framesPerRecorded + 1;
  const pad = Math.min(Math.floor(4 * motionSmoothing), numFrames - 1);
  const weights = Array.from({ length: 2 * pad + 1 }, (_, i) => Math.exp(-0.5 * ((i - pad) / motionSmoothing) ** 2));
  const total = weights.reduce((a, b) => a + b);
  const lines = new Float64Array(numFrames * size);
  for (let t = 0; t < numFrames; t++) {
    const k = Math.floor(t / framesPerRecorded), part = t / framesPerRecorded - k, after = Math.min(k + 1, numRecorded - 1);
    for (let i = 0; i < size; i++) lines[t * size + i] = recorded[k * size + i] * (1 - part) + recorded[after * size + i] * part;
  }
  // continuing the movement by odd reflection keeps the end poses in place
  const last = numFrames - 1;
  const valueAt = (t, i) => (t < 0 ? 2 * lines[i] - lines[-t * size + i]
    : t > last ? 2 * lines[last * size + i] - lines[(2 * last - t) * size + i] : lines[t * size + i]);
  return Array.from({ length: numFrames }, (_, t) => Float32Array.from({ length: size }, (_, i) => {
    let sum = 0;
    for (let w = -pad; w <= pad; w++) sum += weights[w + pad] * valueAt(t + w, i);
    return sum / total;
  }));
}

/** name = clipName(clockMinute): makes the file name of a clip without its extension, such as '1008'. */
export function clipName(clockMinute) {
  return [Math.floor(clockMinute / 60) || 12, clockMinute % 60].map((n) => String(n).padStart(2, '0')).join('');
}

/** Resolves when an element fires an event, and rejects when it fires an error. */
function once(element, event) {
  return new Promise((resolve, reject) => {
    element.addEventListener(event, resolve, { once: true });
    element.addEventListener('error', () => reject(new Error(`could not play ${element.src}`)), { once: true });
  });
}

/**
 * image = await copyFrame(video, context)
 * Copies the frame that a video shows to an ImageBitmap, by way of a canvas of the same size. Firefox on Android makes
 * empty pictures directly from a video, without an error. A frame may also come late, so an empty copy is tried again.
 */
async function copyFrame(video, context) {
  const { width, height } = context.canvas;
  for (let attempt = 0; attempt < FRAME_ATTEMPTS; attempt++) {
    context.clearRect(0, 0, width, height); context.drawImage(video, 0, 0, width, height);
    // the video is opaque, so a transparent pixel means that nothing was drawn
    if (context.getImageData(width >> 1, height >> 1, 1, 1).data[3]) return createImageBitmap(context.canvas);
    await new Promise((resolve) => { setTimeout(resolve, FRAME_RETRY_MS); });
  }
  throw new Error(`could not copy a frame of ${video.src}`);
}

/**
 * images = await readFrames(url, numFrames, fps)
 * Downloads a video and copies each of its frames to an ImageBitmap, so that any two can be blended at any time.
 */
async function readFrames(url, numFrames, fps) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${response.status}`);
  const video = document.createElement('video');
  video.muted = true; video.playsInline = true; video.preload = 'auto';
  const source = URL.createObjectURL(await response.blob());
  try {
    const ready = once(video, 'loadeddata');
    video.src = source;
    await ready;
    const canvas = document.createElement('canvas'), images = [];
    canvas.width = video.videoWidth; canvas.height = video.videoHeight;
    const context = canvas.getContext('2d', { willReadFrequently: true });
    for (let k = 0; k < numFrames; k++) {
      const seeked = once(video, 'seeked');
      video.currentTime = (k + 0.5) / fps;                       // the middle of the frame, so that rounding cannot pick a neighbour
      await seeked;
      images.push(await copyFrame(video, context));
    }
    return images;
  } finally {
    video.removeAttribute('src'); video.load();
    URL.revokeObjectURL(source);
  }
}

/** Downloads clips when asked and keeps only those in use, since each takes about 50 MB of memory. */
export class ClipLibrary {
  /** new ClipLibrary(config): config is the content of config.json. */
  constructor(config) {
    this.config = config;
    this.clips = new Map();                                      // clock minute to a clip, or null while it downloads
  }

  /** seconds = library.movementSec(clockMinute): how long a clip moves before it shows the time. */
  movementSec(clockMinute) {
    return ((this.config.clips[clockMinute].frames - 1) * this.config.framesPerRecorded) / this.config.animationFps;
  }

  /** clip = library.get(clockMinute): the clip if it has been downloaded, and otherwise null. */
  get(clockMinute) {
    return this.clips.get(clockMinute) ?? null;
  }

  /**
   * loaded = await library.load(clockMinute)
   * Downloads a clip unless that has been done or started. Returns whether this call made it available; a failed
   * download is forgotten, so that it can be tried again. A clip has images (one per recorded frame), poses (one
   * per animation frame), hourLimb and minuteLimb.
   */
  async load(clockMinute) {
    if (this.clips.has(clockMinute)) return false;
    this.clips.set(clockMinute, null);
    const { config } = this, { frames, hourLimb, minuteLimb } = config.clips[clockMinute], url = `clips/${clipName(clockMinute)}`;
    try {
      const [images, packed] = await Promise.all([
        readFrames(`${url}.mp4`, frames, config.videoFps),
        fetch(`${url}.bin`).then((response) => { if (!response.ok) throw new Error(`${url}.bin: ${response.status}`); return response.arrayBuffer(); })]);
      const recorded = Float32Array.from(new Int16Array(packed), (value) => value / config.poseScale);
      if (!this.clips.has(clockMinute)) { images.forEach((image) => image.close()); return false; }
      this.clips.set(clockMinute, { images, poses: animatePoses(recorded, config.pointNames.length, config), hourLimb, minuteLimb });
      return true;
    } catch (error) {
      this.clips.delete(clockMinute);
      throw error;
    }
  }

  /** library.keepOnly(clockMinutes): frees the memory of all other clips. */
  keepOnly(clockMinutes) {
    for (const [clockMinute, clip] of this.clips) {
      if (clockMinutes.includes(clockMinute)) continue;
      clip?.images.forEach((image) => image.close());
      this.clips.delete(clockMinute);
    }
  }
}
