"""Reads and writes the fly clips that the clock plays.

A library is a folder in one of two formats. Both have a video per clock time, such as 1008.mp4 for 10:08, of a fly turned
upright and centred on its thorax. The last frame of a clip shows the time. The formats store the rest differently:
- original clips, from build_clip_library.py: 1008.npz holds the pose in each frame and says which two limbs are the hands
- the website, from build_web.py: clips/1008.bin holds the pose in each frame, and config.json says which limbs are the hands

A clock minute is a time on the 12-hour face: minutes since 12:00, 0 to 719.
Positions are in thorax lengths from the centre of the clock, x to the right and y up.
"""
import json
import subprocess
from functools import lru_cache
from pathlib import Path

import cv2
import numpy as np

NUM_CLOCK_MINUTES = 720
FACE_RADIUS = 3.95                # radius of the clock face, and half the width of the clip pictures, thorax lengths
FRAMES_PER_RECORDED = 3           # animation frames per recorded frame
ANIMATION_FPS = 45                # with 3 frames per recorded frame, movement recorded at 150 fps plays at one-tenth speed
MOTION_SMOOTHING = 2.5            # standard deviation of the Gaussian that smooths poses, animation frames
VIDEO_QUALITY = 18                # x264 constant rate factor; lower is better and larger
NUM_CACHED_CLIPS = 4

POINT_NAMES = ['wing_left', 'wing_right', 'antennae_midpoint', 'right_eye', 'left_eye', 'left_front_thorax',
               'right_front_thorax', 'base_thorax', 'tip_abdomen', 'right_middle_femur_base',
               'right_middle_femur_tibia_joint', 'left_middle_femur_base', 'left_middle_femur_tibia_joint',
               'right_front_leg_tip', 'right_middle_leg_tip', 'right_back_leg_tip', 'left_back_leg_tip',
               'left_middle_leg_tip', 'left_front_leg_tip', 'right_outer_wing', 'left_outer_wing']
# the tracked point at the tip of each limb
LIMB_TIPS = {'left wing': 'wing_left', 'right wing': 'wing_right',
             'left front leg': 'left_front_leg_tip', 'right front leg': 'right_front_leg_tip',
             'left middle leg': 'left_middle_leg_tip', 'right middle leg': 'right_middle_leg_tip',
             'left back leg': 'left_back_leg_tip', 'right back leg': 'right_back_leg_tip'}


def clip_stem(clock_minute):
    """
    stem = clip_stem(clock_minute)
    Makes the file name, without extension, of the clip for one time.
    Inputs:
    clock_minute: time on the clock face; int, 0 to 719
    Outputs:
    stem: hour and minute, such as '1008'; str
    """
    return f'{clock_minute // 60 or 12:02d}{clock_minute % 60:02d}'


def write_clip(folder, clock_minute, images, poses, hour_limb, minute_limb):
    """
    write_clip(folder, clock_minute, images, poses, hour_limb, minute_limb)
    Writes the .mp4 and .npz file of one clip, replacing any that exist. Needs the ffmpeg program.
    Inputs:
    folder: library folder, which must exist; Path or str
    clock_minute: time the last frame shows; int, 0 to 719
    images: video of the fly; recorded frames x size x size, uint8, with an even size
    poses: the tracked points in the order of POINT_NAMES; recorded frames x points x 2, thorax lengths
    hour_limb, minute_limb: limbs that are the hands; str, keys of LIMB_TIPS
    """
    assert len(images) == len(poses) and poses.shape[1:] == (len(POINT_NAMES), 2)
    assert hour_limb in LIMB_TIPS and minute_limb in LIMB_TIPS
    stem = Path(folder) / clip_stem(clock_minute)
    height, width = images.shape[1:]
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-f', 'rawvideo', '-pix_fmt', 'gray', '-s', f'{width}x{height}', '-r', '15',
                    '-i', '-', '-pix_fmt', 'yuv420p', '-crf', str(VIDEO_QUALITY), f'{stem}.mp4'], input=images.tobytes(), check=True)
    np.savez(f'{stem}.npz', poses=poses.astype(np.float32), hour_limb=hour_limb, minute_limb=minute_limb)


def animate_poses(poses):
    """
    animated = animate_poses(poses)
    Interpolates poses to the animation frame rate and smooths them in time. The first and last poses do not change.
    Inputs:
    poses: recorded poses; recorded frames x points x 2
    Outputs:
    animated: animation frames x points x 2, where recorded frame i is animation frame i * FRAMES_PER_RECORDED
    """
    at = np.arange((len(poses) - 1) * FRAMES_PER_RECORDED + 1) / FRAMES_PER_RECORDED
    before = np.floor(at).astype(int); after = np.ceil(at).astype(int); part = (at - before)[:, None, None]
    animated = poses[before] * (1 - part) + poses[after] * part
    # continuing the movement by odd reflection keeps the end poses in place
    pad = min(int(4 * MOTION_SMOOTHING), len(animated) - 1)
    padded = np.pad(animated, ((pad, pad), (0, 0), (0, 0)), mode='reflect', reflect_type='odd')
    weights = np.exp(-.5 * (np.arange(-pad, pad + 1) / MOTION_SMOOTHING) ** 2); weights /= weights.sum()
    windows = np.lib.stride_tricks.sliding_window_view(padded, 2 * pad + 1, axis=0)       # animation frames x points x 2 x window
    return windows @ weights


class ClipLibrary:
    """Finds and loads the clips in a library folder."""

    def __init__(self, folder):
        """
        ClipLibrary(folder)
        Lists the times that have a clip. Raises FileNotFoundError if there are none.
        Inputs:
        folder: library folder; Path or str
        """
        self.folder = Path(folder); config_file = self.folder / 'config.json'
        # contents of the website's config.json, or None for original clips
        self.web_config = json.loads(config_file.read_text()) if config_file.exists() else None
        if self.web_config:
            self.folder = self.folder / 'clips'
        self.clock_minutes = [m for m in range(NUM_CLOCK_MINUTES) if all(
            (self.folder / f'{clip_stem(m)}{suffix}').exists() for suffix in ('.mp4', '.bin' if self.web_config else '.npz'))]
        if not self.clock_minutes:
            raise FileNotFoundError(f'No fly clips in {self.folder}')
        # caches belong to this library, so they are made here and not on the class
        self.load = lru_cache(NUM_CACHED_CLIPS)(self._load)
        self.movement_sec = lru_cache(None)(self._movement_sec)

    def nearest(self, clock_minute):
        """
        nearest_minute = library.nearest(clock_minute)
        Finds the time with a clip that is closest to a given time, going around the clock.
        Inputs:
        clock_minute: time on the clock face; int, 0 to 719
        Outputs:
        nearest_minute: clock_minute itself if it has a clip; int, 0 to 719
        """
        half = NUM_CLOCK_MINUTES // 2
        return min(self.clock_minutes, key=lambda m: abs((m - clock_minute + half) % NUM_CLOCK_MINUTES - half))

    def read_recording(self, clock_minute):
        """
        recording = library.read_recording(clock_minute)
        Reads everything about a clip except its video.
        Inputs:
        clock_minute: time that has a clip; int, 0 to 719
        Outputs:
        recording: 'poses' (recorded frames x points x 2), 'hour_limb' and 'minute_limb' (keys of LIMB_TIPS); dict
        """
        stem = self.folder / clip_stem(clock_minute)
        if self.web_config:
            description = self.web_config['clips'][clock_minute]
            packed = np.fromfile(f'{stem}.bin', dtype='<i2').reshape(description['frames'], len(POINT_NAMES), 2)
            return dict(poses=packed / self.web_config['poseScale'], hour_limb=description['hourLimb'], minute_limb=description['minuteLimb'])
        with np.load(f'{stem}.npz') as f:
            return dict(poses=f['poses'], hour_limb=str(f['hour_limb']), minute_limb=str(f['minute_limb']))

    def _movement_sec(self, clock_minute):
        """
        seconds = library.movement_sec(clock_minute)
        Computes how long the clip for a time, or the nearest one, moves before it shows the time.
        Inputs:
        clock_minute: time on the clock face; int, 0 to 719
        Outputs:
        seconds: length of the movement on screen; float
        """
        return (len(self.read_recording(self.nearest(clock_minute))['poses']) - 1) * FRAMES_PER_RECORDED / ANIMATION_FPS

    def _load(self, clock_minute):
        """
        clip = library.load(clock_minute)
        Loads the clip for a time, or the nearest one, and remembers the latest NUM_CACHED_CLIPS.
        Inputs:
        clock_minute: time on the clock face; int, 0 to 719
        Outputs:
        clip: 'images' (recorded frames x size x size, uint8), 'poses' (animation frames x points x 2),
            'hour_limb' and 'minute_limb' (keys of LIMB_TIPS), and 'shows_time', which is False when the clip is
            for another time; dict
        """
        nearest = self.nearest(clock_minute)
        stem = self.folder / clip_stem(nearest)
        recording = self.read_recording(nearest); recorded = recording['poses']
        clip = dict(recording, poses=animate_poses(recorded), shows_time=nearest == clock_minute)
        video = cv2.VideoCapture(f'{stem}.mp4'); images = []
        while True:
            ok, image = video.read()                                      # size x size x 3
            if not ok:
                break
            images.append(image[..., 0])
        video.release()
        if len(images) != len(recorded):
            raise ValueError(f'{stem}.mp4 has {len(images)} frames but its poses have {len(recorded)}')
        clip['images'] = np.array(images)
        return clip
