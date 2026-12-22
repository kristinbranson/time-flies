"""Tests of the fly clock. They run without a screen."""
import os
import sys
from datetime import datetime
from zoneinfo import ZoneInfo

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import numpy as np
import pytest
from PySide6.QtCore import QPoint, QPointF, QSettings, Qt
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication

from flyclock.app import ClockWindow, zone_label
from flyclock.clip_library import ClipLibrary, POINT_NAMES, animate_poses, clip_stem, write_clip
from flyclock.face import LOOKS, POINT_COLORS, hand_outline, look_for_width
from flyclock.launcher import add_to_applications_menu
from flyclock.timeline import DISSOLVE_SEC, DemoSchedule, Player, RealSchedule, hand_angles

UTC, NUM_FRAMES, IMAGE_SIZE = ZoneInfo('UTC'), 31, 64
MOVEMENT_SEC = (NUM_FRAMES - 1) / 15


def moment(hour, minute, second=0., zone=UTC, month=1):
    """
    seconds = moment(hour, minute, second=0., zone=UTC, month=1)
    Makes a moment on the first day of a month in 2026.
    Inputs:
    hour, minute, second: time of day; zone: ZoneInfo; month: 1 to 12
    Outputs:
    seconds: seconds since 1970; float
    """
    return datetime(2026, month, 1, hour, minute, tzinfo=zone).timestamp() + second


@pytest.fixture(scope='module')
def library(tmp_path_factory):
    """
    library = library(tmp_path_factory)
    Writes a library with clips for 12:00 and 10:08 whose brightness and points change steadily.
    Outputs:
    library: ClipLibrary
    """
    folder = tmp_path_factory.mktemp('clips')
    images = np.linspace(50, 200, NUM_FRAMES)[:, None, None] * np.ones((1, IMAGE_SIZE, IMAGE_SIZE))
    poses = np.linspace(0, 1, NUM_FRAMES)[:, None, None] * np.linspace(.5, 2, 2 * len(POINT_NAMES)).reshape(1, -1, 2)
    for clock_minute in (0, 608):
        write_clip(folder, clock_minute, images.astype(np.uint8), poses, 'left front leg', 'right wing')
    return ClipLibrary(folder)


@pytest.fixture
def window(library, tmp_path):
    """
    window = window(library, tmp_path)
    Opens a clock window whose settings are kept in a temporary file.
    Outputs:
    window: ClockWindow
    """
    app = QApplication.instance() or QApplication([])
    window = ClockWindow(library, QSettings(str(tmp_path / 'settings.ini'), QSettings.IniFormat))
    yield window
    window.close(); app.processEvents()


@pytest.mark.parametrize('clock_minute, angles', [(0, (0, 0)), (180, (90, 0)), (390, (195, 180)), (719, (359.5, 354))])
def test_hand_angles(clock_minute, angles):
    assert hand_angles(clock_minute) == angles


def test_every_point_has_a_color():
    assert set(POINT_COLORS) == set(POINT_NAMES)


def test_hand_outline_starts_at_centre_and_ends_at_tip():
    outline = hand_outline(np.array([0., 2.]), .4)
    assert np.allclose(outline[[0, 2]], [[0, 0], [0, 2]]) and np.isclose(np.ptp(outline[:, 0]), .4)


def test_looks_get_simpler():
    assert [look_for_width(w) for w in (400, 399, 200, 199, 1)] == [LOOKS[i] for i in (0, 1, 1, 2, 2)]


def test_library_round_trip(library):
    assert library.clock_minutes == [0, 608] and clip_stem(0) == '1200' and clip_stem(608) == '1008'
    clip = library.load(608)
    assert clip['shows_time'] and clip['hour_limb'] == 'left front leg' and clip['minute_limb'] == 'right wing'
    assert clip['images'].shape == (NUM_FRAMES, IMAGE_SIZE, IMAGE_SIZE)
    assert np.abs(clip['images'].mean((1, 2)) - np.linspace(50, 200, NUM_FRAMES)).max() < 4
    assert np.isclose(library.movement_sec(608), MOVEMENT_SEC)


def test_nearest_clip_goes_around_twelve(library):
    assert library.nearest(715) == 0 and library.nearest(600) == 608
    assert not library.load(715)['shows_time']


def test_animation_keeps_end_poses():
    poses = np.random.default_rng(0).normal(size=(20, 3, 2))
    animated = animate_poses(poses)
    assert animated.shape == (58, 3, 2) and np.allclose(animated[[0, -1]], poses[[0, -1]])


def test_clock_minute_zones_offsets_and_daylight_saving():
    london = RealSchedule(ZoneInfo('Europe/London'))
    assert london.clock_minute(moment(10, 8)) == 608
    assert london.clock_minute(moment(10, 8, month=7)) == 668
    assert RealSchedule(ZoneInfo('Asia/Kolkata')).clock_minute(moment(0, 0)) == 330
    assert RealSchedule(UTC, 1).clock_minute(moment(23, 30)) == 30
    assert RealSchedule(UTC, -1).clock_minute(moment(0, 5)) == 665


def test_default_is_the_computers_time():
    now = datetime.now()
    assert RealSchedule().clock_minute(now.timestamp()) == now.hour % 12 * 60 + now.minute


def test_clip_lands_when_its_minute_begins():
    player = Player(RealSchedule(UTC), lambda m: 5.)
    player.layers(moment(10, 7, 10))
    assert player.layers(moment(10, 7, 54.9))[-1]['clock_minute'] == 607
    first = player.layers(moment(10, 7, 55.1))
    assert [layer['clock_minute'] for layer in first] == [607, 608] and np.isclose(sum(layer['weight'] for layer in first), 1)
    landed = player.layers(moment(10, 8))
    assert len(landed) == 1 and np.isclose(landed[0]['elapsed'], 5.)


def test_startup_plays_the_current_minute():
    layers = Player(RealSchedule(UTC), lambda m: 5.).layers(moment(10, 8, 20))
    assert layers == [dict(clock_minute=608, elapsed=0., weight=1.)]


def test_replay_and_takeover_by_the_next_minute():
    player = Player(RealSchedule(UTC), lambda m: 5.)
    player.layers(moment(10, 8, 1)); player.layers(moment(10, 8, 30)); player.replay(moment(10, 8, 53))
    assert np.isclose(player.layers(moment(10, 8, 54.5))[-1]['elapsed'], 1.5)
    assert player.layers(moment(10, 8, 56))[-1]['clock_minute'] == 609
    assert np.isclose(player.layers(moment(10, 9))[-1]['elapsed'], 5.)


def test_clock_set_back():
    player = Player(RealSchedule(UTC), lambda m: 5.)
    player.layers(moment(10, 8, 1)); player.replay(moment(10, 8, 40))
    assert player.layers(moment(10, 8, 10))[-1]['elapsed'] == 0


def test_demo_goes_through_all_times_once_each():
    player = Player(DemoSchedule([0, 95, 170], 1000., hold_sec=2.), lambda m: 3.)
    shown = [player.layers(1000 + t)[-1]['clock_minute'] for t in np.arange(0, 30, .02)]
    changes = [shown[0]] + [b for a, b in zip(shown[:-1], shown[1:]) if a != b]
    assert changes == [0, 95, 170, 0, 95, 170]


def test_zone_label():
    assert [zone_label('', 0), zone_label('', 1), zone_label('Europe/London', -2), zone_label('America/St_Johns', 0)] == [
        '', '+1 h', 'London -2 h', 'St Johns']


def test_first_start_is_in_the_middle_of_the_screen(window):
    assert window.geometry().center() == window.screen().availableGeometry().center()


def test_click_replays_and_drag_does_not(window):
    window.resize(300, 300)
    window.player.play_start -= 100
    QTest.mouseClick(window, Qt.LeftButton, pos=QPoint(150, 150))
    assert window.layers[-1]['elapsed'] < DISSOLVE_SEC and len(window.layers) == 2
    window.player.play_start -= 100; before = window.player.play_start
    # from the rim outward: a resize
    QTest.mousePress(window, Qt.LeftButton, pos=QPoint(290, 150)); QTest.mouseMove(window, QPoint(320, 150))
    QTest.mouseRelease(window, Qt.LeftButton, pos=QPoint(320, 150))
    assert window.player.play_start == before and window.width() == window.height() > 320


def test_buttons_do_not_cover_the_face(window):
    for width in (72, 120, 320, 900):
        window.set_clock_width(width)
        for rect in window.button_rects().values():
            # the nearest point of a round button to the centre of the clock
            centre = QPointF(rect.x() + rect.width() / 2, rect.y() + rect.height() / 2)
            assert window.distance_from_centre(centre) - rect.width() / 2 > window.width() / 2 * .93


def test_close_button(window):
    window.show_buttons(True)
    QTest.mouseClick(window, Qt.LeftButton, pos=window.button_rects()['close'].center())
    assert not window.isVisible()


def test_options_are_remembered(library, window):
    window.set_zone('Asia/Tokyo', 2); window.set_option('on_top', True); window.set_clock_width(200); window.close()
    again = ClockWindow(library, window.settings)
    assert (again.zone_name, again.offset_hours, again.on_top, again.width()) == ('Asia/Tokyo', 2, True, 200)
    again.close()


def test_title_bar_and_menu(window):
    window.set_option('title_bar', True)
    assert not window.windowFlags() & Qt.FramelessWindowHint and window.mask().isEmpty()
    window.set_option('title_bar', False)
    assert window.windowFlags() & Qt.FramelessWindowHint
    names = [action.text() for action in window.make_menu().actions() if action.text()]
    linux_only = ['Add to applications menu'] if sys.platform.startswith('linux') else []
    assert names == ['Replay', 'Time zone', 'Offset', 'Size', 'Always on top', 'Show title bar', *linux_only, 'Minimize', 'Quit']


def test_add_to_applications_menu(window, library, tmp_path, monkeypatch):
    monkeypatch.setenv('XDG_DATA_HOME', str(tmp_path / 'data'))
    monkeypatch.setattr('flyclock.launcher.launch_command', lambda: ['/a b/fly$clock', '100%'])
    lines = add_to_applications_menu(library).read_text().splitlines()
    assert r'Exec="/a b/fly\\$clock" "100%%"' in lines and lines[0] == '[Desktop Entry]'
    assert (tmp_path / 'data' / 'applications' / 'flyclock.png').stat().st_size > 0


@pytest.mark.parametrize('width', [72, 199, 320, 640])
def test_draws_at_every_size(window, width):
    window.set_clock_width(width)
    image = window.grab().toImage()
    assert image.width() == width and image.pixelColor(0, width - 1).alpha() == 0 and image.pixelColor(width // 2, width // 2).lightness() > 240
