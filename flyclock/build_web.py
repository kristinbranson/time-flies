"""Makes the fly clock's website from the clip library. Run it with: python -m flyclock.build_web <output folder>

The result is a folder of plain files that any web server can serve. It needs the ffmpeg program.
"""
import argparse
import json
import os
import shutil
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np
from PySide6.QtGui import QFontDatabase, QGuiApplication

from flyclock import face, timeline
from flyclock.app import DEFAULT_LIBRARY, FONT_FOLDER
from flyclock.clip_library import (ANIMATION_FPS, FACE_RADIUS, FRAMES_PER_RECORDED, LIMB_TIPS, MOTION_SMOOTHING, NUM_CLOCK_MINUTES,
                                   POINT_NAMES, ClipLibrary, clip_stem)
from flyclock.launcher import make_icon

WEB_FOLDER = Path(__file__).parent / 'web'
VIDEO_FPS = 15                    # frame rate of the clip videos
POSE_SCALE = 4000                 # poses are stored as 16-bit integers: thorax lengths times this
VIDEO_QUALITY = 20                # x264 constant rate factor; lower is better and larger
KEYFRAME_INTERVAL = 12            # frames; browsers reach every frame quickly when complete frames are frequent
NUM_WORKERS = 24


def camel_case(name):
    """
    camel = camel_case(name)
    Converts a Python name to a JavaScript one.
    Inputs:
    name: such as 'min_width'; str
    Outputs:
    camel: such as 'minWidth'; str
    """
    first, *rest = name.lower().split('_')
    return first + ''.join(part.capitalize() for part in rest)


def make_look_config():
    """
    config = make_look_config()
    Collects the settings that the website shares with the desktop clock, so that each is only written once.
    Outputs:
    config: contents of config.json, without the clips; dict
    """
    config = {camel_case(name): getattr(face, name) for name in (
        'RIM_SHARE', 'MINUTE_TICK_SHARE', 'NUMBER_RADIUS', 'TRAIL_PIECE_FRAMES', 'LABEL_HEIGHT', 'MIN_LABEL_PIXELS', 'MAX_LABEL_SHARE',
        'WIDEST_AT', 'HAND_OPACITY', 'TRAIL_OPACITY', 'PLAIN_HOUR_LENGTH', 'PLAIN_MINUTE_LENGTH', 'PLAIN_OUTLINE', 'INK', 'FACE_COLOR',
        'LIMB_COLORS', 'POINT_COLORS')}
    config.update(looks=[{camel_case(name): list(value) if name == 'numbers' else value for name, value in look.items()} for look in face.LOOKS],
                  handFadeSec=timeline.HAND_FADE_SEC, trailSec=timeline.TRAIL_SEC, faceRadius=FACE_RADIUS, limbTips=LIMB_TIPS,
                  pointNames=POINT_NAMES, animationFps=ANIMATION_FPS, framesPerRecorded=FRAMES_PER_RECORDED,
                  motionSmoothing=MOTION_SMOOTHING, videoFps=VIDEO_FPS, poseScale=POSE_SCALE)
    return config


def convert_clip(library, clock_minute, folder):
    """
    description = convert_clip(library, clock_minute, folder)
    Writes the video and poses of one clip in the form that the website reads.
    Inputs:
    library: source of the clips; ClipLibrary
    clock_minute: time on the clock face; int, 0 to 719
    folder: where to write the .mp4 and .bin file; Path
    Outputs:
    description: number of recorded 'frames', 'hourLimb' and 'minuteLimb'; dict
    """
    stem = clip_stem(clock_minute)
    with np.load(library.folder / f'{stem}.npz') as f:
        poses, hour_limb, minute_limb = f['poses'], str(f['hour_limb']), str(f['minute_limb'])
    packed = np.round(poses * POSE_SCALE)                                 # recorded frames x points x 2
    # points far outside the face may exceed the range of 16-bit integers and are not visible
    np.clip(packed, -32767, 32767).astype('<i2').tofile(folder / f'{stem}.bin')
    subprocess.run(['ffmpeg', '-v', 'error', '-y', '-threads', '2', '-i', str(library.folder / f'{stem}.mp4'), '-pix_fmt', 'yuv420p',
                    '-crf', str(VIDEO_QUALITY), '-g', str(KEYFRAME_INTERVAL), '-bf', '0', '-movflags', '+faststart', '-map_metadata', '-1',
                    str(folder / f'{stem}.mp4')], check=True)
    return dict(frames=len(poses), hourLimb=hour_limb, minuteLimb=minute_limb)


def main():
    """
    main()
    Reads the command line and makes the website. Files of the same names in the output folder are replaced.
    """
    parser = argparse.ArgumentParser(description="Makes the fly clock's website.")
    parser.add_argument('output', type=Path, help='folder for the website')
    parser.add_argument('--library', type=Path, default=DEFAULT_LIBRARY, help='folder with the fly clips, which must cover all 720 times')
    args = parser.parse_args()
    library = ClipLibrary(args.library)
    assert len(library.clock_minutes) == NUM_CLOCK_MINUTES, 'the website needs a clip for every time'
    shutil.copytree(WEB_FOLDER, args.output, dirs_exist_ok=True)
    shutil.copytree(FONT_FOLDER, args.output / 'fonts', dirs_exist_ok=True)
    clip_folder = args.output / 'clips'; clip_folder.mkdir(exist_ok=True)
    with ThreadPoolExecutor(NUM_WORKERS) as pool:
        clips = list(pool.map(lambda clock_minute: convert_clip(library, clock_minute, clip_folder), library.clock_minutes))
    (args.output / 'config.json').write_text(json.dumps(dict(make_look_config(), clips=clips)))
    # the icon is a picture of the clock; drawing it needs no screen
    os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
    app = QGuiApplication.instance() or QGuiApplication([])
    for font_file in FONT_FOLDER.glob('*.ttf'):
        QFontDatabase.addApplicationFont(str(font_file))
    make_icon(library).save(str(args.output / 'icon.png'))
    del app
    # tells GitHub Pages to serve the files as they are
    (args.output / '.nojekyll').touch()


if __name__ == '__main__':
    main()
