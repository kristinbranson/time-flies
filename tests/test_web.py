"""Checks that the website's JavaScript behaves like the Python it was written from. Needs Node.js."""
import json
import shutil
import subprocess
from pathlib import Path
from zoneinfo import ZoneInfo

import numpy as np
import pytest

from flyclock.app import DEFAULT_LIBRARY
from flyclock.build_web import WEB_FOLDER, convert_clip, make_look_config
from flyclock.clip_library import NUM_CLOCK_MINUTES, POINT_NAMES, ClipLibrary, animate_poses, write_clip
from flyclock.timeline import DemoSchedule, Player, RealSchedule

START = 1767261590.                # 9:59:50 UTC on January 1, 2026
RUNS = [dict(zone='UTC', offsetHours=0), dict(zone='Europe/London', offsetHours=-2), dict(zone='Asia/Kolkata', offsetHours=13),
        dict(zone='America/New_York', offsetHours=0, start=1772953170.),       # the spring change of the clocks
        dict(zone='UTC', offsetHours=0, demo=[0, 95, 170, 608])]


@pytest.mark.skipif(shutil.which('node') is None, reason='Node.js is not installed')
def test_javascript_matches_python():
    rng = np.random.default_rng(0); poses = rng.normal(size=(30, 4, 2)); runs = []
    for run in RUNS:
        moments = run.get('start', START) + np.cumsum(rng.uniform(.05, .7, 600))
        runs.append(dict(run, moments=moments.tolist(), replays=[100, 250, 251]))
    config = make_look_config()
    result = subprocess.run(['node', str(Path(__file__).with_name('run_web_timeline.mjs')), WEB_FOLDER.resolve().as_uri()],
                            input=json.dumps(dict(poses=poses.tolist(), settings=config, runs=runs)), capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    output = json.loads(result.stdout)
    assert np.allclose(np.reshape(output['animated'], (-1, 4, 2)), animate_poses(poses), atol=1e-5)
    for run, shown in zip(runs, output['runs']):
        schedule = DemoSchedule(run['demo'], run['moments'][0]) if 'demo' in run else RealSchedule(ZoneInfo(run['zone']), run['offsetHours'])
        player = Player(schedule, lambda clock_minute: 4 + clock_minute % 3)
        for i, (moment, layers) in enumerate(zip(run['moments'], shown)):
            if i in run['replays']:
                player.replay(moment)
            expected = player.layers(moment)
            assert [layer['clockMinute'] for layer in layers] == [layer['clock_minute'] for layer in expected], (run['zone'], i)
            for name in ('elapsed', 'weight'):
                assert np.allclose([layer[name] for layer in layers], [layer[name] for layer in expected], atol=2e-3), (run['zone'], i, name)


def test_desktop_clock_reads_the_websites_clips(tmp_path):
    rng = np.random.default_rng(0); folder = tmp_path / 'original'; site = tmp_path / 'site'
    folder.mkdir(); (site / 'clips').mkdir(parents=True)
    images = np.full((20, 64, 64), 120, np.uint8) + np.arange(20, dtype=np.uint8)[:, None, None]
    write_clip(folder, 5, images, rng.uniform(-3, 3, (20, len(POINT_NAMES), 2)), 'left wing', 'right back leg')
    original = ClipLibrary(folder); clips = [{}] * NUM_CLOCK_MINUTES
    clips[5] = convert_clip(original, 5, site / 'clips')
    (site / 'config.json').write_text(json.dumps(dict(make_look_config(), clips=clips)))
    website = ClipLibrary(site); first, second = original.load(5), website.load(5)
    assert website.clock_minutes == [5] and website.movement_sec(5) == original.movement_sec(5)
    assert (second['hour_limb'], second['minute_limb'], second['shows_time']) == ('left wing', 'right back leg', True)
    assert np.allclose(first['poses'], second['poses'], atol=2e-4)
    assert np.abs(first['images'].astype(int) - second['images']).max() <= 6


def test_the_website_has_every_clip():
    library = ClipLibrary(DEFAULT_LIBRARY)
    assert library.clock_minutes == list(range(NUM_CLOCK_MINUTES))
    assert all(library.movement_sec(clock_minute) > 3 for clock_minute in library.clock_minutes)


def test_config_can_be_written_as_json():
    config = make_look_config()
    assert json.loads(json.dumps(config)) == config and set(config['looks'][0]) >= {'minWidth', 'numbers', 'dotSize', 'hourWidth'}
