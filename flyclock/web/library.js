// Downloads the fly clips. config.json, made by build_web.py, describes them and holds the settings of the clock's look.

const DECODE_QUEUE = 4;                      // compressed frames that wait for the decoder; more would only take memory
const DECODE_LIMIT_MS = 30000;               // a clip normally takes a second or less, and a few on a slow device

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
 * { codec, description, chunks } = readMovie(buffer)
 * Finds what a VideoDecoder needs in one of the clips. They are MP4 files with one video, whose frames follow each other.
 * codec: name of the video format; description: its settings; chunks: type ('key' or 'delta') and data of each compressed frame
 */
function readMovie(buffer) {
  const bytes = new Uint8Array(buffer), view = new DataView(buffer), boxes = {};
  // the file consists of boxes: length, name and content, which can be more boxes
  const find = (from, to) => {
    for (let at = from, size; at < to; at += size) {
      const name = String.fromCharCode(...bytes.subarray(at + 4, at + 8));
      size = view.getUint32(at) || to - at; boxes[name] = at;
      if (['moov', 'trak', 'mdia', 'minf', 'stbl'].includes(name)) find(at + 8, at + size);
      if (name === 'stsd') find(at + 102, at + size);            // skips the fixed part of the video's description
    }
  };
  find(0, buffer.byteLength);
  const number = (name, i) => view.getUint32(boxes[name] + 12 + 4 * i);
  const description = bytes.slice(boxes.avcC + 8, boxes.avcC + view.getUint32(boxes.avcC));
  const codec = `avc1.${[...description.subarray(1, 4)].map((value) => value.toString(16).padStart(2, '0')).join('')}`;
  const keys = new Set(Array.from({ length: number('stss', 0) }, (_, i) => number('stss', i + 1) - 1));
  let position = number('stco', 1);
  const chunks = Array.from({ length: number('stsz', 1) }, (_, k) => {
    const data = bytes.subarray(position, position + number('stsz', k + 2));
    position += data.length;
    return { type: keys.has(k) ? 'key' : 'delta', data };
  });
  return { codec, description, chunks };
}

/**
 * images = await decodeFrames(buffer, numFrames)
 * Decodes the frames of a clip and copies each to an ImageBitmap. Chrome on Android shows wrong pictures if a decoder is told
 * to finish while some of them are not copied yet (https://issues.chromium.org/issues/579043455), so it never is: the start
 * of the clip follows its end, until all frames have come out.
 */
async function decodeFrames(buffer, numFrames) {
  const { codec, description, chunks } = readMovie(buffer), images = [], context = document.createElement('canvas').getContext('2d');
  let fail, copying = Promise.resolve(), numDecoded = 0;
  const failure = new Promise((_, reject) => { fail = reject; });
  const copy = async (frame) => {
    images[frame.timestamp] = await createImageBitmap(frame);
    frame.close();
  };
  const output = (frame) => {
    if (frame.timestamp >= numFrames) { frame.close(); return; }
    numDecoded++;
    copying = copying.then(() => copy(frame)); copying.catch(fail);
  };
  const decoder = new VideoDecoder({ output, error: fail }), timer = setTimeout(() => fail(new Error('the decoder is stuck')), DECODE_LIMIT_MS);
  const work = async () => {
    decoder.configure({ codec, description });
    for (let k = 0; numDecoded < numFrames; k++) {
      decoder.decode(new EncodedVideoChunk({ timestamp: k, ...chunks[k % chunks.length] }));
      while (decoder.decodeQueueSize >= DECODE_QUEUE && numDecoded < numFrames) {
        await new Promise((resolve) => { decoder.addEventListener('dequeue', resolve, { once: true }); setTimeout(resolve, 20); });
      }
    }
    await copying;
    // reading a pixel waits until the copies are complete; a slow device could otherwise lose the last ones with the decoder
    context.drawImage(images.at(-1), 0, 0); context.getImageData(0, 0, 1, 1);
  };
  try {
    await Promise.race([work(), failure]);
    return images;
  } catch (error) {
    images.forEach((image) => image.close());
    throw error;
  } finally {
    clearTimeout(timer);
    if (decoder.state !== 'closed') decoder.close();
  }
}

/**
 * images = await playFrames(file, numFrames, fps)
 * Copies the frames from a video element that goes to each of them, for browsers that cannot decode the clip as above.
 */
async function playFrames(file, numFrames, fps) {
  const video = document.createElement('video');
  video.muted = true; video.playsInline = true; video.preload = 'auto';
  const source = URL.createObjectURL(file);
  try {
    const ready = once(video, 'loadeddata');
    video.src = source;
    await ready;
    const images = [];
    for (let k = 0; k < numFrames; k++) {
      const seeked = once(video, 'seeked');
      video.currentTime = (k + 0.5) / fps;                       // the middle of the frame, so that rounding cannot pick a neighbour
      await seeked;
      images.push(await createImageBitmap(video));
    }
    return images;
  } finally {
    video.removeAttribute('src'); video.load();
    URL.revokeObjectURL(source);
  }
}

/**
 * images = await readFrames(url, numFrames, fps)
 * Downloads a video and copies each of its frames to an ImageBitmap, so that any two can be blended at any time.
 */
async function readFrames(url, numFrames, fps) {
  const response = await fetch(url);
  if (!response.ok) throw new Error(`${url}: ${response.status}`);
  const file = await response.blob();
  if ('VideoDecoder' in window) {
    // a video element on Android often gives an earlier frame than the one it was sent to
    try { return await decodeFrames(await file.arrayBuffer(), numFrames); } catch (error) { console.warn(error); }
  }
  return playFrames(file, numFrames, fps);
}

/**
 * shown = hasPicture(images)
 * Checks whether a clip's first or last image shows anything. Firefox on Android makes empty images from a video, without an
 * error (https://bugzilla.mozilla.org/show_bug.cgi?id=1526207).
 */
function hasPicture(images) {
  const canvas = document.createElement('canvas'), context = canvas.getContext('2d'); canvas.width = canvas.height = 1;
  // the videos are opaque, so a transparent pixel means that nothing was drawn
  return [images[0], images.at(-1)].some((image) => { context.drawImage(image, 0, 0, 1, 1); return context.getImageData(0, 0, 1, 1).data[3] > 0; });
}

/** Downloads clips when asked and keeps only those in use, since each takes about 50 MB of memory. */
export class ClipLibrary {
  /** new ClipLibrary(config): config is the content of config.json. */
  constructor(config) {
    this.config = config;
    this.clips = new Map();                                      // clock minute to a clip, or null while it downloads
    this.showsFly = null;                                        // whether this browser can show the videos; null until a clip is there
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
      this.showsFly ||= hasPicture(images);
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
