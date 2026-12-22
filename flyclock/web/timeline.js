// Decides which clip the clock plays at each moment. This is timeline.py in JavaScript, and a test compares the two.
// Moments are seconds since 1970. A clock minute is a time on the 12-hour face: minutes since 12:00, 0 to 719.

export const NUM_CLOCK_MINUTES = 720;
export const DISSOLVE_SEC = 1;               // length of the dissolve from one clip to the next

/**
 * [hourAngle, minuteAngle] = handAngles(clockMinute)
 * Computes where the hands of a clock point, in degrees clockwise from 12.
 */
export function handAngles(clockMinute) {
  return [clockMinute / 2, (clockMinute % 60) * 6];
}

/** Shows the current time. Each clip starts early enough to end exactly when its minute begins. */
export class RealSchedule {
  /**
   * new RealSchedule(zone, offsetHours)
   * zone: time zone such as 'Europe/London', or '' for the computer's; offsetHours: hours added to its time.
   */
  constructor(zone = '', offsetHours = 0) {
    this.offsetHours = offsetHours;
    this.format = new Intl.DateTimeFormat('en-US', { hour: 'numeric', minute: 'numeric', hourCycle: 'h23', timeZone: zone || undefined });
  }

  /** clockMinute = schedule.clockMinute(moment): computes the time on the clock face at a moment. */
  clockMinute(moment) {
    const parts = Object.fromEntries(this.format.formatToParts(new Date(moment * 1000)).map(({ type, value }) => [type, Number(value)]));
    const minutes = (parts.hour + this.offsetHours) * 60 + parts.minute;
    return ((minutes % NUM_CLOCK_MINUTES) + NUM_CLOCK_MINUTES) % NUM_CLOCK_MINUTES;
  }

  /**
   * { clockMinute, start } = schedule.currentClip(now, movementSec)
   * Finds the clip to show now, which is that of the next minute if it is due to start, and the moment it is due.
   * movementSec: function giving the seconds of movement in the clip for a clock minute.
   */
  currentClip(now, movementSec) {
    const minuteStart = Math.floor(now / 60) * 60;
    let current;
    for (const start of [minuteStart + 60, minuteStart]) {
      const clockMinute = this.clockMinute(start);
      current = { clockMinute, start: start - movementSec(clockMinute) };
      if (current.start <= now) break;
    }
    return current;
  }

  /** nextMinute = schedule.next(clockMinute): finds the time shown after another. */
  next(clockMinute) {
    return (clockMinute + 1) % NUM_CLOCK_MINUTES;
  }
}

/** Goes through a list of times without waiting for the real minutes to pass. */
export class DemoSchedule {
  /** new DemoSchedule(clockMinutes, firstStart, holdSec): holdSec is how long each time is shown after its movement. */
  constructor(clockMinutes, firstStart, holdSec = 5) {
    Object.assign(this, { clockMinutes, firstStart, holdSec });
  }

  /** The same as RealSchedule.currentClip. */
  currentClip(now, movementSec) {
    const lengths = this.clockMinutes.map((m) => movementSec(m) + this.holdSec);
    const round = lengths.reduce((a, b) => a + b);
    let intoRound = (now - this.firstStart) % round, i = 0;
    while (i < lengths.length - 1 && intoRound >= lengths[i]) intoRound -= lengths[i++];
    // rounding keeps the start of one showing identical between calls
    return { clockMinute: this.clockMinutes[i], start: Math.round((now - intoRound) * 1000) / 1000 };
  }

  /** The same as RealSchedule.next. */
  next(clockMinute) {
    return this.clockMinutes[(this.clockMinutes.indexOf(clockMinute) + 1) % this.clockMinutes.length];
  }
}

/** Follows a schedule, dissolves between clips and replays the current clip when asked. */
export class Player {
  /** new Player(schedule, movementSec, settleSec): settleSec is how long the picture keeps changing after a movement. */
  constructor(schedule, movementSec, settleSec) {
    Object.assign(this, { schedule, movementSec, settleSec, current: null, playStart: 0, previous: null });
  }

  /** player.replay(now): starts the current clip again. */
  replay(now) {
    if (!this.current) return;
    this.previous = { clockMinute: this.current.clockMinute, elapsed: now - this.playStart };
    this.playStart = now;
  }

  /**
   * layers = player.layers(now)
   * Finds what to draw now, and moves on to the next clip when it is due. The result is one clip, or two during a
   * dissolve with the new one last. Each has its clockMinute, the seconds elapsed since it began and its share of the
   * picture, weight.
   */
  layers(now) {
    const wanted = this.schedule.currentClip(now, this.movementSec);
    if (!this.current || wanted.clockMinute !== this.current.clockMinute || wanted.start !== this.current.start) {
      this.previous = this.current && { clockMinute: this.current.clockMinute, elapsed: now - this.playStart };
      this.current = wanted;
      // when the movement is already over, as at startup or after a change of time zone, play it from now
      this.playStart = now - wanted.start > this.movementSec(wanted.clockMinute) ? now : wanted.start;
    }
    // the computer's clock was set back
    this.playStart = Math.min(this.playStart, now);
    const elapsed = now - this.playStart, layer = { clockMinute: this.current.clockMinute, elapsed, weight: 1 };
    if (!this.previous || elapsed >= DISSOLVE_SEC) {
      this.previous = null;
      return [layer];
    }
    const u = elapsed / DISSOLVE_SEC;
    layer.weight = u * u * (3 - 2 * u);
    return [{ ...this.previous, weight: 1 - layer.weight }, layer];
  }

  /** still = player.isStill(layers): checks whether the picture has stopped changing. */
  isStill(layers) {
    return layers.length === 1 && layers[0].elapsed > this.movementSec(layers[0].clockMinute) + this.settleSec;
  }
}
