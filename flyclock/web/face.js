// Draws the clock face at any size on a canvas. This is face.py in JavaScript; its settings come from there, in config.json.
// Positions are in thorax lengths from the centre of the clock, x to the right and y up.

import { handAngles } from './timeline.js';

const FULL_CIRCLE = 2 * Math.PI;

/** unit = direction(degrees): the point at distance 1 from the centre at an angle clockwise from 12. */
function direction(degrees) {
  return [Math.sin((degrees * Math.PI) / 180), Math.cos((degrees * Math.PI) / 180)];
}

/**
 * drawClock(context, centre, width, library, layers, label)
 * Draws the whole clock. A clip that has not been downloaded is replaced by plain hands that show its time.
 * context: canvas context whose units are page pixels; centre: [x, y] and width: of the clock, page pixels
 * layers: what to show, from Player.layers; label: short text on the lower edge of the clock, or ''
 */
export function drawClock(context, centre, width, library, layers, label) {
  const { config } = library, look = config.looks.find(({ minWidth }) => width >= minWidth);
  const facePixels = (width / 2) * (1 - 2 * config.rimShare), scale = facePixels / config.faceRadius;
  const font = (pixels) => `700 ${pixels}px Lato, "DejaVu Sans", sans-serif`;
  const tipOf = (pose, limb) => { const i = config.pointNames.indexOf(config.limbTips[limb]); return [pose[2 * i], pose[2 * i + 1]]; };
  const line = (points) => { context.beginPath(); points.forEach(([x, y]) => context.lineTo(x * scale, -y * scale)); };
  const disc = (x, y, radius) => { context.beginPath(); context.arc(x, y, radius, 0, FULL_CIRCLE); context.fill(); };
  const dot = (point, color, opacity) => {
    context.globalAlpha = opacity; context.fillStyle = color; disc(point[0] * scale, -point[1] * scale, (look.dotSize / 2) * scale);
  };

  context.save();
  context.translate(...centre);
  // dark ring, then the face
  context.fillStyle = config.ink; disc(0, 0, width / 2);
  context.fillStyle = config.faceColor; disc(0, 0, facePixels);

  // video of the fly
  const frameRate = config.animationFps;
  const clips = layers.map(({ clockMinute }) => library.get(clockMinute));
  context.save();
  context.beginPath(); context.arc(0, 0, facePixels, 0, FULL_CIRCLE); context.clip();
  context.imageSmoothingQuality = 'high';
  layers.forEach(({ elapsed }, i) => {
    if (!clips[i]) return;
    const { images } = clips[i], last = images.length - 1;
    const position = Math.min(Math.floor(elapsed * frameRate) / config.framesPerRecorded, last), k = Math.floor(position), part = position - k;
    // the older clip is opaque, and the newer one covers it by its weight; within a clip, the two nearest frames are mixed
    const share = i ? layers[i].weight : clips.length > 1 && !clips[1] ? layers[0].weight : 1;
    for (const [frame, opacity] of [[k, (share * (1 - part)) / (1 - share * part || 1)], [k + 1, share * part]]) {
      if (opacity <= 0 || frame > last) continue;
      context.globalAlpha = Math.min(opacity, 1);
      context.drawImage(images[frame], -facePixels, -facePixels, 2 * facePixels, 2 * facePixels);
    }
  });
  context.restore();

  // trails behind the limb tips of the newest clip
  const clip = clips.at(-1), layer = layers.at(-1);
  if (clip) {
    const now = Math.floor(layer.elapsed * frameRate), trailFrames = Math.floor(config.trailSec * frameRate), piece = config.trailPieceFrames;
    const stop = Math.min(now, clip.poses.length - 1);
    context.lineWidth = look.trailWidth * scale; context.lineCap = 'butt'; context.lineJoin = 'round';
    for (const limb of look.dots === 'all' ? Object.keys(config.limbTips) : [clip.hourLimb, clip.minuteLimb]) {
      context.strokeStyle = config.limbColors[limb];
      // each piece is one line of a single opacity; pieces start at fixed frames, so they do not shift between pictures
      for (let start = Math.floor(Math.max(0, now - trailFrames) / piece) * piece; start < stop; start += piece) {
        const end = Math.min(start + piece, stop);
        context.globalAlpha = Math.max(0, config.trailOpacity * (1 - (now - (start + end) / 2) / trailFrames) * layer.weight);
        line(clip.poses.slice(start, end + 1).map((pose) => tipOf(pose, limb)));
        context.stroke();
      }
    }
  }

  // ticks and numbers
  context.globalAlpha = 1; context.strokeStyle = config.ink; context.lineCap = 'butt';
  for (let minute = 0; minute < 60; minute += look.tickStep) {
    const unit = direction(6 * minute), isHour = minute % 5 === 0;
    context.lineWidth = look.tickWidth * (isHour ? 1 : config.minuteTickShare) * scale;
    line([config.faceRadius - (isHour ? 0.3 : 0.15), config.faceRadius].map((r) => [r * unit[0], r * unit[1]]));
    context.stroke();
  }
  const numberPixels = look.numberHeight * scale;
  context.font = font(numberPixels); context.textAlign = 'center'; context.textBaseline = 'alphabetic'; context.lineJoin = 'round';
  for (const number of look.numbers) {
    const [x, y] = direction(30 * number), text = String(number), size = context.measureText(text);
    // centre the drawn shape of the number, not its line of text
    const left = x * config.numberRadius * scale + (size.actualBoundingBoxLeft - size.actualBoundingBoxRight) / 2;
    const base = -y * config.numberRadius * scale + (size.actualBoundingBoxAscent - size.actualBoundingBoxDescent) / 2;
    // a light outline keeps the number readable over a dark part of the video
    context.lineWidth = numberPixels * 0.15; context.strokeStyle = config.faceColor; context.strokeText(text, left, base);
    context.fillStyle = config.ink; context.fillText(text, left, base);
  }

  // hands and dots; the hands appear once the fly has stopped
  layers.forEach(({ clockMinute, elapsed, weight }, i) => {
    const plain = !clips[i], pose = plain ? null : clips[i].poses[Math.min(Math.floor(elapsed * frameRate), clips[i].poses.length - 1)];
    const shown = weight * (plain ? 1 : Math.min(Math.max((elapsed - library.movementSec(clockMinute)) / config.handFadeSec, 0), 1));
    const limbs = plain ? [] : [clips[i].hourLimb, clips[i].minuteLimb];
    const tips = plain
      ? handAngles(clockMinute).map((angle, h) => direction(angle).map((v) => v * [config.plainHourLength, config.plainMinuteLength][h]))
      : limbs.map((limb) => tipOf(pose, limb));
    // the hour hand lies on top of the minute hand, and both under the dots
    for (const h of [1, 0]) {
      const [x, y] = tips[h], half = [look.hourWidth, look.minuteWidth][h] / 2 / Math.hypot(x, y), at = config.widestAt;
      context.globalAlpha = shown * config.handOpacity; context.fillStyle = plain ? 'white' : config.limbColors[limbs[h]];
      line([[0, 0], [at * x - y * half, at * y + x * half], [x, y], [at * x + y * half, at * y - x * half]]);
      context.closePath(); context.fill();
      if (plain) { context.globalAlpha = shown; context.lineWidth = config.plainOutline * scale; context.strokeStyle = config.ink; context.stroke(); }
    }
    if (plain) return;
    if (look.dots === 'all') config.pointNames.forEach((name, p) => dot([pose[2 * p], pose[2 * p + 1]], config.pointColors[name], weight));
    else for (const h of [1, 0]) dot(tips[h], config.limbColors[limbs[h]], weight);
  });
  // centre of the thorax, where the hands start
  dot([0, 0], 'white', 1);

  if (label) {
    // light text on a dark tab that continues the ring at the bottom of the clock
    let pixels = Math.max(config.labelHeight * scale, config.minLabelPixels);
    context.font = font(pixels);
    const share = context.measureText(label).width / (config.maxLabelShare * width);
    if (share > 1) { pixels /= share; context.font = font(pixels); }
    const tabWidth = context.measureText(label).width + pixels, tabHeight = 1.35 * pixels;
    // the lower corners of the tab touch the edge of the clock
    const bottom = Math.sqrt((width / 2) ** 2 - (tabWidth / 2) ** 2);
    context.globalAlpha = 1; context.fillStyle = config.ink;
    context.beginPath(); context.roundRect(-tabWidth / 2, bottom - tabHeight, tabWidth, tabHeight, tabHeight / 3); context.fill();
    context.fillStyle = 'white'; context.textBaseline = 'middle'; context.fillText(label, 0, bottom - tabHeight / 2 + pixels * 0.05);
  }
  context.restore();
}
