// Downloads the fly clips. config.json, made by build_web.py, describes them and holds the settings of the clock's look.

const FRAME_ATTEMPTS = 10, FRAME_RETRY_MS = 50;  // tries to copy a frame of a video, and the wait between them
const PLAY_RATES = [2, 1, 0.5];              // speeds at which a video is played to copy its frames, until none is missing
const PLAY_EXTRA_MS = 3000;                  // how much longer than expected playing may take
const MAX_MISSING_SHARE = 0.1;               // share of the frames that may be replaced by the nearest one

let mustPlay = false;                        // whether this browser only gives the frames of a video that is playing
let gl = null;                               // WebGL context that copies them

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
 * Copies the frame at which a video is paused to an ImageBitmap, by way of a canvas of the same size. A frame may come
 * late, so an empty copy is tried again. Returns null if it stays empty, as it does in Firefox on Android.
 */
async function copyFrame(video, context) {
  const { width, height } = context.canvas;
  for (let attempt = 0; attempt < FRAME_ATTEMPTS; attempt++) {
    context.clearRect(0, 0, width, height); context.drawImage(video, 0, 0, width, height);
    // the video is opaque, so a transparent pixel means that nothing was drawn
    if (context.getImageData(width >> 1, height >> 1, 1, 1).data[3]) return createImageBitmap(context.canvas);
    await new Promise((resolve) => { setTimeout(resolve, FRAME_RETRY_MS); });
  }
  return null;
}

/** images = await copyPausedFrames(video, numFrames, fps): copies all frames by going to each; null if they are empty. */
async function copyPausedFrames(video, numFrames, fps) {
  const canvas = document.createElement('canvas'), images = [];
  canvas.width = video.videoWidth; canvas.height = video.videoHeight;
  const context = canvas.getContext('2d', { willReadFrequently: true });
  for (let k = 0; k < numFrames; k++) {
    const seeked = once(video, 'seeked');
    video.currentTime = (k + 0.5) / fps;                         // the middle of the frame, so that rounding cannot pick a neighbour
    await seeked;
    const image = await copyFrame(video, context);
    if (!image) { images.forEach((copied) => copied.close()); return null; }
    images.push(image);
  }
  return images;
}

/** data = readWithWebGL(video): reads the frame that a video shows as ImageData, or null if it is a single color. */
function readWithWebGL(video) {
  const { videoWidth: width, videoHeight: height } = video;
  if (!gl || gl.isContextLost()) {
    gl = document.createElement('canvas').getContext('webgl');
    if (!gl) throw new Error('WebGL is not available');
    const texture = gl.createTexture();
    gl.bindTexture(gl.TEXTURE_2D, texture);
    // needed for pictures whose sides are not powers of 2
    for (const side of [gl.TEXTURE_WRAP_S, gl.TEXTURE_WRAP_T]) gl.texParameteri(gl.TEXTURE_2D, side, gl.CLAMP_TO_EDGE);
    gl.texParameteri(gl.TEXTURE_2D, gl.TEXTURE_MIN_FILTER, gl.LINEAR);
    gl.bindFramebuffer(gl.FRAMEBUFFER, gl.createFramebuffer());
    gl.framebufferTexture2D(gl.FRAMEBUFFER, gl.COLOR_ATTACHMENT0, gl.TEXTURE_2D, texture, 0);
  }
  gl.texImage2D(gl.TEXTURE_2D, 0, gl.RGBA, gl.RGBA, gl.UNSIGNED_BYTE, video);
  const data = new ImageData(width, height), pixels = new Uint32Array(data.data.buffer);
  gl.readPixels(0, 0, width, height, gl.RGBA, gl.UNSIGNED_BYTE, new Uint8Array(data.data.buffer));
  return pixels.some((pixel) => pixel !== pixels[0]) ? data : null;
}

/**
 * pictures = await copyWhilePlaying(video, rate, limitMs)
 * Plays a video and copies each new picture that it shows. Its clock does not tell exactly which frame is on screen.
 * rate: speed; limitMs: when to stop if the video has not ended
 * pictures: an ImageBitmap for each, and the video's 'time' when it was first seen, in order
 */
async function copyWhilePlaying(video, rate, limitMs) {
  const pictures = []; let latest = null, request, timer;
  const copy = () => {
    const data = readWithWebGL(video), pixels = data && new Uint32Array(data.data.buffer);
    if (!data || latest?.every((pixel, i) => pixel === pixels[i])) return;
    latest = pixels; pictures.push({ time: video.currentTime, image: createImageBitmap(data) });
  };
  const step = () => { copy(); request = requestAnimationFrame(step); };
  // until the video is back at its start it shows the end, and the first copy is slow
  const rewound = once(video, 'seeked');
  video.currentTime = 0; video.playbackRate = rate;
  await rewound;
  readWithWebGL(video);
  const ended = once(video, 'ended'), late = new Promise((resolve) => { timer = setTimeout(resolve, limitMs); });
  try {
    await video.play();
    step();
    await Promise.race([ended, late]);
    copy();
  } finally {
    clearTimeout(timer); cancelAnimationFrame(request); video.pause();
  }
  return Promise.all(pictures.map(async ({ time, image }) => ({ time, image: await image })));
}

/**
 * images = await copyPlayingFrames(video, numFrames, fps)
 * Copies all frames while the video plays, faster than normal and then slower if any were missed. No two neighbouring
 * frames of a clip are the same, so when there are as many pictures as frames, they are the frames.
 */
async function copyPlayingFrames(video, numFrames, fps) {
  // a video that is not on the page may not play
  video.style.cssText = 'position: fixed; left: 0; top: 0; width: 2px; height: 2px; opacity: 0.01; pointer-events: none';
  document.body.append(video);
  let best = [];
  try {
    for (const rate of PLAY_RATES) {
      const pictures = await copyWhilePlaying(video, rate, (1000 * numFrames) / fps / rate + PLAY_EXTRA_MS);
      if (pictures.length === numFrames) { best.forEach(({ image }) => image.close()); return pictures.map(({ image }) => image); }
      const [worse, better] = Math.abs(pictures.length - numFrames) < Math.abs(best.length - numFrames) ? [best, pictures] : [pictures, best];
      worse.forEach(({ image }) => image.close()); best = better;
    }
  } finally {
    video.remove();
  }
  if (best.length < (1 - MAX_MISSING_SHARE) * numFrames) {
    best.forEach(({ image }) => image.close());
    throw new Error(`copied only ${best.length} of ${numFrames} frames`);
  }
  // with a few missing, each frame gets the picture closest to it in time, and the last one gets the last picture
  return Array.from({ length: numFrames }, (_, k) => (k === numFrames - 1 ? best.at(-1)
    : best.reduce((near, other) => (Math.abs(other.time * fps - k) < Math.abs(near.time * fps - k) ? other : near))).image);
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
    const images = mustPlay ? null : await copyPausedFrames(video, numFrames, fps);
    if (images) return images;
    mustPlay = true;
    return await copyPlayingFrames(video, numFrames, fps);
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
