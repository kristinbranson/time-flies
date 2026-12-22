// Runs the website's animation and timeline on the input of test_web.py, read as JSON, and prints the result as JSON.
import { readFileSync } from 'node:fs';
const [webFolder] = process.argv.slice(2);
const { animatePoses } = await import(`${webFolder}/library.js`);
const { DemoSchedule, Player, RealSchedule } = await import(`${webFolder}/timeline.js`);

const input = JSON.parse(readFileSync(0, 'utf8'));
const animated = animatePoses(Float32Array.from(input.poses.flat(2)), input.poses[0].length, input.settings).map((pose) => [...pose]);
const runs = input.runs.map(({ zone, offsetHours, demo, moments, replays }) => {
  const schedule = demo ? new DemoSchedule(demo, moments[0]) : new RealSchedule(zone, offsetHours);
  const player = new Player(schedule, (clockMinute) => 4 + (clockMinute % 3), 1.5);
  return moments.map((moment, i) => { if (replays.includes(i)) player.replay(moment); return player.layers(moment); });
});
console.log(JSON.stringify({ animated, runs }));
