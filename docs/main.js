// The fly clock's web page. Add ?demo to its address to go through many times without waiting.

import { drawClock } from './face.js';
import { ClipLibrary, clipName } from './library.js';
import { DemoSchedule, NUM_CLOCK_MINUTES, Player, RealSchedule } from './timeline.js';

const STILL_CHECK_MS = 200;                  // time between checks for the next clip while nothing moves
const RETRY_SEC = 15;                        // wait after a failed download
const EARLY_SEC = 20;                        // a clip that is due sooner is downloaded even while something moves
const DEMO_STEP = 65;                        // minutes between the times of the demo, which shows both hands at many angles
const MAX_OFFSET = 23;                       // hours

const element = (id) => document.getElementById(id);
const canvas = element('clock'), stage = element('stage'), zoneSelect = element('zone'), foldButton = makeFoldButton(), note = makeNote();
const now = () => Date.now() / 1000;
const isDemo = new URLSearchParams(location.search).has('demo');
const wantsLessMotion = matchMedia('(prefers-reduced-motion: reduce)');

const zones = Intl.supportedValuesOf('timeZone');
const options = readOptions();
showOptions();                               // before anything loads, so that hidden settings do not appear for a moment

const config = await (await fetch('config.json')).json();
const library = new ClipLibrary(config), movementSec = (clockMinute) => library.movementSec(clockMinute);
const player = new Player(makeSchedule(), movementSec, Math.max(config.handFadeSec, config.trailSec));
let view = window;                           // window that shows the clock: this page or the small window on top
let nextStep = null;                         // function that cancels the next step of the animation
let shown = '';                              // describes the picture on the canvas if it does not change, and is empty otherwise
let retryAt = 0;                             // moment after a failed download when the next may start

/** button = makeFoldButton(): adds the arrow that hides and shows the settings. It is made here so that an older saved page works too. */
function makeFoldButton() {
  const button = document.createElement('button'); button.id = 'fold'; button.setAttribute('aria-controls', 'controls');
  button.innerHTML = '<svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true"><path d="M3 5.5l5 5 5-5" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>';
  element('controls').append(button);
  return button;
}

/** note = makeNote(): adds a note, hidden for now, for browsers that cannot show the fly. */
function makeNote() {
  const note = document.createElement('p'); note.id = 'note'; note.hidden = true;
  note.innerHTML = 'The fly can’t be shown in this browser. Try Chrome or the <a href="https://github.com/kristinbranson/time-flies#android-app">Android app</a>.';
  element('controls').prepend(note);
  return note;
}

/**
 * options = readOptions()
 * Reads what this browser remembers: the time zone ('' for the computer's), the offset in hours and whether the settings
 * are hidden (folded).
 */
function readOptions() {
  try {
    const { zone, offsetHours, folded } = JSON.parse(localStorage.getItem('flyclock') ?? '{}');
    return { zone: zones.includes(zone) ? zone : '', offsetHours: Number.isInteger(offsetHours) ? offsetHours : 0, folded: folded === true };
  } catch {
    return { zone: '', offsetHours: 0, folded: false };          // storage is blocked or its content is not ours
  }
}

/** schedule = makeSchedule(): makes the schedule for the current options. */
function makeSchedule() {
  if (!isDemo) return new RealSchedule(options.zone, options.offsetHours);
  return new DemoSchedule(Array.from({ length: NUM_CLOCK_MINUTES / 5 }, (_, i) => (i * DEMO_STEP) % NUM_CLOCK_MINUTES), now());
}

/** setOptions(changes): changes, remembers and shows the options. */
function setOptions(changes) {
  Object.assign(options, changes);
  try { localStorage.setItem('flyclock', JSON.stringify(options)); } catch { /* storage is blocked, so the options last until the page closes */ }
  if (!('folded' in changes)) player.schedule = makeSchedule();
  showOptions(); step();
}

/** text = offsetText(): describes the offset, such as '+1 h'. */
function offsetText() {
  return `${options.offsetHours > 0 ? '+' : '−'}${Math.abs(options.offsetHours)} h`;
}

/** text = label(): describes how the time shown differs from the computer's time; '' if it does not. */
function label() {
  if (isDemo) return 'demo';
  return [options.zone.split('/').at(-1).replaceAll('_', ' '), options.offsetHours ? offsetText() : ''].filter(Boolean).join(' ');
}

/** showOptions(): updates the controls. */
function showOptions() {
  element('controls').classList.toggle('folded', options.folded);
  foldButton.setAttribute('aria-expanded', !options.folded); foldButton.title = options.folded ? 'Show the settings' : 'Hide the settings';
  foldButton.setAttribute('aria-label', foldButton.title);
  zoneSelect.value = options.zone;
  element('offset').textContent = options.offsetHours ? offsetText() : '0 h';
  element('earlier').disabled = options.offsetHours <= -MAX_OFFSET; element('later').disabled = options.offsetHours >= MAX_OFFSET;
}

/**
 * download(clockMinutes, canWait): downloads the first of these clips that is missing, and frees all others. canWait: whether
 * to download only the first of them, the clip on screen, for now.
 */
async function download(clockMinutes, canWait) {
  library.keepOnly(clockMinutes);
  const missing = clockMinutes.find((clockMinute) => !library.get(clockMinute));
  if (missing === undefined || library.clips.has(missing) || now() < retryAt || (canWait && missing !== clockMinutes[0])) return;
  try {
    const loaded = await library.load(missing);
    note.hidden = library.showsFly !== false;
    // a clip that arrives after its movement should have begun plays from its start
    if (loaded && player.current?.clockMinute === missing) { player.previous = null; player.playStart = now(); }
    step();
  } catch (error) {
    console.warn(error);
    retryAt = now() + RETRY_SEC;
  }
}

/** step(): draws the present and arranges the next step: the next picture while something moves, and otherwise later. */
function step() {
  nextStep?.();
  const layers = player.layers(now());
  if (wantsLessMotion.matches) layers.splice(0, layers.length, { ...layers.at(-1), elapsed: 1e6, weight: 1 });
  const { clockMinute } = layers.at(-1), still = player.isStill(layers) || wantsLessMotion.matches || !library.get(clockMinute);
  // the clip on screen comes first, then the one that dissolves into it, then the next one; reading a clip can make a
  // movement halt on a slow device, so the next one waits for its end if there is time
  const isDue = player.schedule.currentClip(now() + EARLY_SEC, movementSec).clockMinute !== clockMinute;
  download([...new Set([clockMinute, layers[0].clockMinute, player.schedule.next(clockMinute)])], !still && !isDue);

  // match the canvas to its size on the page
  const { clientWidth, clientHeight } = canvas, ratio = view.devicePixelRatio, context = canvas.getContext('2d');
  const size = [clientWidth * ratio, clientHeight * ratio].map(Math.round);
  if (canvas.width !== size[0] || canvas.height !== size[1]) [canvas.width, canvas.height] = size;
  // a picture that does not change is drawn only once, to spare the device
  const picture = still && layers.length === 1 ? [clockMinute, Boolean(library.get(clockMinute)), label(), ratio, ...size].join() : '';
  if (!picture || picture !== shown) {
    context.setTransform(ratio, 0, 0, ratio, 0, 0); context.clearRect(0, 0, clientWidth, clientHeight);
    const width = Math.min(clientWidth, clientHeight) - 2;
    if (width > 0) drawClock(context, [clientWidth / 2, clientHeight / 2], width, library, layers, label());
  }
  shown = picture;
  const time = clipName(clockMinute), description = `Time flies showing ${Number(time.slice(0, 2))}:${time.slice(2)}. Press to see the fly move again.`;
  if (canvas.getAttribute('aria-label') !== description) canvas.setAttribute('aria-label', description);

  // the visible window's timers are used, since browsers slow down those of a hidden page
  const visible = view;
  if (still) {
    const timer = visible.setTimeout(step, STILL_CHECK_MS); nextStep = () => visible.clearTimeout(timer);
  } else {
    // many screens refresh more often than the movement has pictures, so wait for the next one instead of drawing one twice
    const frameAt = (elapsed) => Math.floor(elapsed * config.animationFps), drawn = frameAt(layers.at(-1).elapsed);
    let request;
    const wait = () => { request = visible.requestAnimationFrame(() => (frameAt(now() - player.playStart) === drawn ? wait() : step())); };
    wait(); nextStep = () => visible.cancelAnimationFrame(request);
  }
}

/** redraw(): draws the present even if the picture has not changed, for when the canvas may have lost it. */
function redraw() {
  shown = ''; step();
}

/** popOut(): moves the clock to a small window that stays on top of others, until that window is closed. */
async function popOut() {
  const popup = await documentPictureInPicture.requestWindow({ width: 320, height: 320 });
  for (const sheet of document.styleSheets) {
    const link = popup.document.createElement('link'); link.rel = 'stylesheet'; link.href = sheet.href; popup.document.head.append(link);
  }
  popup.document.title = 'Time flies'; popup.document.body.className = 'screen';
  const placeholder = document.createElement('p'); placeholder.textContent = 'The clock is in its own window.';
  stage.append(placeholder); document.body.classList.add('popped-out');
  const popupStage = popup.document.createElement('main'); popupStage.id = 'stage'; popupStage.append(canvas); popup.document.body.append(popupStage);
  nextStep?.(); view = popup;
  popup.addEventListener('resize', redraw);
  popup.addEventListener('pagehide', () => {
    placeholder.remove(); document.body.classList.remove('popped-out');
    stage.append(canvas); view = window; redraw();
  });
  redraw();
}

const replay = () => { player.replay(now()); step(); };
canvas.addEventListener('click', replay);
canvas.addEventListener('keydown', (event) => { if (event.key === 'Enter' || event.key === ' ') { event.preventDefault(); replay(); } });
zoneSelect.append(new Option('This computer', ''), ...zones.map((zone) => new Option(zone.replaceAll('_', ' '), zone)));
zoneSelect.addEventListener('change', () => setOptions({ zone: zoneSelect.value }));
element('earlier').addEventListener('click', () => setOptions({ offsetHours: options.offsetHours - 1 }));
element('later').addEventListener('click', () => setOptions({ offsetHours: options.offsetHours + 1 }));
foldButton.addEventListener('click', () => setOptions({ folded: !options.folded }));
if ('documentPictureInPicture' in window) { element('popout').hidden = false; element('popout').addEventListener('click', popOut); }
if (document.fullscreenEnabled) {
  element('fullscreen').hidden = false;
  element('fullscreen').addEventListener('click', () => document.documentElement.requestFullscreen());
}
window.addEventListener('resize', redraw);
document.addEventListener('visibilitychange', redraw);
canvas.addEventListener('contextrestored', redraw);
document.fonts.load('700 20px Lato').then(redraw, () => {});
showOptions();
step();
