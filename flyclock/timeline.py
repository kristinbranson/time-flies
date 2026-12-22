"""Decides which clip the clock plays at each moment. Moments are seconds since 1970, as from time.time()."""
import math
from datetime import datetime, timedelta

DISSOLVE_SEC = 1.                 # length of the dissolve from one clip to the next
HAND_FADE_SEC = .3                # how long the hands take to appear once the fly has stopped
TRAIL_SEC = 1.5                   # how long the trail of a limb tip stays visible


def hand_angles(clock_minute):
    """
    hour_angle, minute_angle = hand_angles(clock_minute)
    Computes where the hands of a clock point.
    Inputs:
    clock_minute: minutes since 12:00; int, 0 to 719
    Outputs:
    hour_angle, minute_angle: degrees clockwise from 12
    """
    return clock_minute / 2, clock_minute % 60 * 6


class RealSchedule:
    """Shows the current time. Each clip starts early enough to end exactly when its minute begins."""

    def __init__(self, zone=None, offset_hours=0):
        """
        RealSchedule(zone=None, offset_hours=0)
        Inputs:
        zone: time zone to show, or None for the computer's; ZoneInfo or None
        offset_hours: hours added to the time in that zone; int
        """
        self.zone, self.offset_hours = zone, offset_hours

    def clock_minute(self, moment):
        """
        clock_minute = schedule.clock_minute(moment)
        Computes the time on the clock face at a moment.
        Inputs:
        moment: seconds since 1970; float
        Outputs:
        clock_minute: minutes since 12:00; int, 0 to 719
        """
        shown = datetime.fromtimestamp(moment, self.zone) + timedelta(hours=self.offset_hours)
        return shown.hour % 12 * 60 + shown.minute

    def current_clip(self, now, movement_sec):
        """
        current = schedule.current_clip(now, movement_sec)
        Finds the clip to show now: that of the next minute if it is due to start, and otherwise that of this minute.
        Inputs:
        now: seconds since 1970; float
        movement_sec: function giving the seconds of movement in the clip for a clock minute
        Outputs:
        current: 'clock_minute' of the clip and the moment it is due to 'start'; dict
        """
        minute_start = math.floor(now / 60) * 60
        for start in (minute_start + 60, minute_start):
            clock_minute = self.clock_minute(start)
            current = dict(clock_minute=clock_minute, start=start - movement_sec(clock_minute))
            if current['start'] <= now:
                return current
        return current


class DemoSchedule:
    """Goes through a list of times without waiting for the real minutes to pass."""

    def __init__(self, clock_minutes, first_start, hold_sec=5.):
        """
        DemoSchedule(clock_minutes, first_start, hold_sec=5.)
        Inputs:
        clock_minutes: times to show in turn, over and over; list of ints
        first_start: moment the first clip starts; float, seconds since 1970
        hold_sec: how long each time is shown after its movement; float
        """
        self.clock_minutes, self.first_start, self.hold_sec = clock_minutes, first_start, hold_sec

    def current_clip(self, now, movement_sec):
        """
        current = schedule.current_clip(now, movement_sec)
        Finds the clip to show now. Inputs and outputs are those of RealSchedule.current_clip.
        """
        lengths = [movement_sec(m) + self.hold_sec for m in self.clock_minutes]
        into_round = (now - self.first_start) % sum(lengths)
        for clock_minute, length in zip(self.clock_minutes, lengths):
            if into_round < length:
                break
            into_round -= length
        # rounding keeps the start of one showing identical between calls
        return dict(clock_minute=clock_minute, start=round(now - into_round, 3))


class Player:
    """Follows a schedule, dissolves between clips and replays the current clip when asked."""

    def __init__(self, schedule, movement_sec):
        """
        Player(schedule, movement_sec)
        Inputs:
        schedule: what to show when; RealSchedule or DemoSchedule
        movement_sec: function giving the seconds of movement in the clip for a clock minute
        """
        self.schedule, self.movement_sec = schedule, movement_sec
        self.current = None       # what the schedule last asked for
        self.play_start = 0.      # moment the current clip began to play
        self.previous = None      # layer that dissolves into the current clip

    def replay(self, now):
        """
        player.replay(now)
        Starts the current clip again.
        Inputs:
        now: seconds since 1970; float
        """
        if self.current is not None:
            self.previous = dict(clock_minute=self.current['clock_minute'], elapsed=now - self.play_start)
            self.play_start = now

    def layers(self, now):
        """
        layers = player.layers(now)
        Finds what to draw now, and moves on to the next clip when it is due.
        Inputs:
        now: seconds since 1970; float
        Outputs:
        layers: one clip, or two during a dissolve with the new one last. Each has its 'clock_minute', the seconds
            'elapsed' since it began and its share of the picture, 'weight'; list of dicts
        """
        wanted = self.schedule.current_clip(now, self.movement_sec)
        if wanted != self.current:
            self.previous = self.current and dict(clock_minute=self.current['clock_minute'], elapsed=now - self.play_start)
            self.current, self.play_start = wanted, wanted['start']
            # when the movement is already over, as at startup or after a change of time zone, play it from now
            if now - self.play_start > self.movement_sec(wanted['clock_minute']):
                self.play_start = now
        # the computer's clock was set back
        self.play_start = min(self.play_start, now)
        elapsed = now - self.play_start
        layer = dict(clock_minute=self.current['clock_minute'], elapsed=elapsed, weight=1.)
        if self.previous is None or elapsed >= DISSOLVE_SEC:
            self.previous = None
            return [layer]
        u = elapsed / DISSOLVE_SEC; layer['weight'] = u * u * (3 - 2 * u)
        return [dict(self.previous, weight=1 - layer['weight']), layer]

    def is_still(self, layers):
        """
        still = player.is_still(layers)
        Checks whether the picture has stopped changing: the fly has landed, its trails are gone and the hands are drawn.
        Inputs:
        layers: from player.layers; list of dicts
        Outputs:
        still: bool
        """
        settled = self.movement_sec(layers[-1]['clock_minute']) + max(HAND_FADE_SEC, TRAIL_SEC)
        return len(layers) == 1 and layers[0]['elapsed'] > settled
