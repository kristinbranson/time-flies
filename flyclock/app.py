"""The fly clock application. Run it with: python -m flyclock.app"""
import argparse
import ctypes
import signal
import sys
import time
from pathlib import Path
from zoneinfo import ZoneInfo, available_timezones

from PySide6.QtCore import QPointF, QRect, QSettings, Qt, QTimer
from PySide6.QtGui import QActionGroup, QColor, QFontDatabase, QGuiApplication, QIcon, QKeySequence, QPainter, QPen, QRegion, QShortcut
from PySide6.QtWidgets import QApplication, QInputDialog, QMenu, QMessageBox, QWidget

from flyclock.clip_library import ANIMATION_FPS, NUM_CLOCK_MINUTES, ClipLibrary
from flyclock.face import INK, draw_clock
from flyclock.launcher import add_to_applications_menu, make_icon
from flyclock.timeline import DemoSchedule, Player, RealSchedule

DEFAULT_LIBRARY = Path(__file__).parent.parent / 'docs'             # the website, whose clips this clock also uses
FONT_FOLDER = Path(__file__).parent / 'fonts'
WINDOWS_APP_ID = 'KristinBranson.FlyClock'                         # the same as in packaging/flyclock.iss
SIZES = {'Small': 160, 'Medium': 320, 'Large': 640}              # pixels
MIN_SIZE = 72                     # smallest clock, pixels
WHEEL_STEP = 1.08                 # size change per notch of the mouse wheel
RESIZE_ZONE = .88                 # dragging beyond this fraction of the radius resizes the clock
STILL_CHECK_MS = 200              # time between checks for the next clip while nothing moves
BUTTON_SHARE, MAX_BUTTON = .16, 28                   # diameter of the corner buttons: share of the clock width, and limit in pixels
BUTTON_LINGER_MS = 700            # how long the corner buttons stay after the mouse leaves
COMMON_ZONES = {'Los Angeles': 'America/Los_Angeles', 'Denver': 'America/Denver', 'Chicago': 'America/Chicago',
                'New York': 'America/New_York', 'São Paulo': 'America/Sao_Paulo', 'London': 'Europe/London', 'Paris': 'Europe/Paris',
                'Nairobi': 'Africa/Nairobi', 'Delhi': 'Asia/Kolkata', 'Beijing': 'Asia/Shanghai', 'Tokyo': 'Asia/Tokyo',
                'Sydney': 'Australia/Sydney', 'UTC': 'UTC'}


def zone_label(zone_name, offset_hours):
    """
    label = zone_label(zone_name, offset_hours)
    Describes how the time shown differs from the computer's time.
    Inputs:
    zone_name: time zone such as 'Europe/London', or '' for the computer's; str
    offset_hours: hours added; int
    Outputs:
    label: such as 'London +1 h', or '' for the computer's time; str
    """
    city = next((city for city, name in COMMON_ZONES.items() if name == zone_name), zone_name.split('/')[-1].replace('_', ' '))
    return ' '.join(part for part in (city, f'{offset_hours:+d} h' if offset_hours else '') if part)


class ClockWindow(QWidget):
    """The clock's window: round and frameless, or with a title bar."""

    def __init__(self, library, settings, demo=False):
        """
        ClockWindow(library, settings, demo=False)
        Restores the saved size, position and options, and starts the clock.
        Inputs:
        library: clips to play; ClipLibrary
        settings: where options are saved; QSettings
        demo: whether to go through the times in the library instead of showing the current time; bool
        """
        super().__init__()
        self.library, self.settings, self.demo = library, settings, demo
        self.zone_name = settings.value('zone', '', str)
        if self.zone_name and self.zone_name not in available_timezones():
            self.zone_name = ''
        self.offset_hours = settings.value('offset_hours', 0, int)
        self.on_top = settings.value('on_top', False, bool)
        self.title_bar = settings.value('title_bar', False, bool)
        self.buttons_shown = False
        self.press = None         # mouse press in progress: its 'position' and whether it is a 'resize'; dict or None
        self.setWindowTitle('Time flies'); self.setMinimumSize(MIN_SIZE, MIN_SIZE)
        self.setAttribute(Qt.WA_TranslucentBackground); self.setMouseTracking(True)
        self.player = Player(self.make_schedule(), library.movement_sec)
        self.layers = self.player.layers(time.time())

        self.timer = QTimer(self); self.timer.setTimerType(Qt.PreciseTimer)
        self.timer.timeout.connect(self.advance)
        self.hide_buttons_timer = QTimer(self); self.hide_buttons_timer.setSingleShot(True)
        self.hide_buttons_timer.timeout.connect(lambda: self.show_buttons(False))
        QShortcut(QKeySequence('Ctrl+Q'), self, activated=self.close)

        # a saved position that is no longer on any screen is ignored
        saved = settings.value('geometry', QRect())
        if saved.isValid() and any(screen.availableGeometry().intersects(saved) for screen in QGuiApplication.screens()):
            self.setGeometry(saved)
        else:
            # Windows would put it in the corner of the screen
            start = QRect(0, 0, SIZES['Medium'], SIZES['Medium'])
            start.moveCenter(QGuiApplication.primaryScreen().availableGeometry().center()); self.setGeometry(start)
        self.apply_window_flags()
        self.advance()

    # ---- time ----

    def make_schedule(self):
        """
        schedule = window.make_schedule()
        Makes the schedule for the current options.
        Outputs:
        schedule: RealSchedule or DemoSchedule
        """
        if self.demo:
            return DemoSchedule(self.library.clock_minutes, time.time())
        return RealSchedule(ZoneInfo(self.zone_name) if self.zone_name else None, self.offset_hours)

    def set_zone(self, zone_name, offset_hours):
        """
        window.set_zone(zone_name, offset_hours)
        Changes and saves the time shown.
        Inputs:
        zone_name: time zone such as 'Europe/London', or '' for the computer's; str
        offset_hours: hours added; int
        """
        self.zone_name, self.offset_hours = zone_name, offset_hours
        self.settings.setValue('zone', zone_name); self.settings.setValue('offset_hours', offset_hours)
        self.player.schedule = self.make_schedule()
        self.advance()

    def ask_for_zone(self):
        """
        window.ask_for_zone()
        Lets the user choose from all time zones.
        """
        names = sorted(available_timezones())
        current = names.index(self.zone_name) if self.zone_name in names else names.index('UTC')
        name, accepted = QInputDialog.getItem(self, 'Time zone', 'Choose a time zone, or type to search:', names, current, True)
        if accepted and name in names:
            self.set_zone(name, self.offset_hours)

    def advance(self):
        """
        window.advance()
        Moves the animation to the present and sets how soon the next step comes.
        """
        self.layers = self.player.layers(time.time())
        still = self.player.is_still(self.layers)
        # one last repaint shows the settled picture
        if not still or self.timer.property('moving'):
            self.update()
        self.timer.setProperty('moving', not still)
        if still and not self.demo:
            # load the next clip while nothing moves
            self.library.load((self.layers[-1]['clock_minute'] + 1) % NUM_CLOCK_MINUTES)
        interval = STILL_CHECK_MS if still else round(1000 / ANIMATION_FPS)
        # the timer repeats, so it is only restarted when its pace changes
        if not self.timer.isActive() or self.timer.interval() != interval:
            self.timer.start(interval)

    def replay(self):
        """
        window.replay()
        Plays the current movement again.
        """
        self.player.replay(time.time()); self.advance()

    # ---- window ----

    def clock_width(self):
        """
        width = window.clock_width()
        Outputs:
        width: diameter of the clock, the largest that fits the window; int, pixels
        """
        return min(self.width(), self.height())

    def apply_window_flags(self):
        """
        window.apply_window_flags()
        Shows the window with the current title bar and always-on-top options, in the same place.
        """
        geometry = self.geometry()
        flags = Qt.Window
        if not self.title_bar:
            flags |= Qt.FramelessWindowHint
            geometry.setSize(geometry.size().scaled(self.clock_width(), self.clock_width(), Qt.KeepAspectRatio))
        if self.on_top:
            flags |= Qt.WindowStaysOnTopHint
        # GNOME ignores always on top for a window that is only hidden and shown again, so the native window is rebuilt
        self.hide(); self.destroy()
        self.setWindowFlags(flags); self.setGeometry(geometry); self.show(); self.update_mask()

    def set_option(self, name, value):
        """
        window.set_option(name, value)
        Changes and saves a window option.
        Inputs:
        name: 'on_top' or 'title_bar'; str
        value: bool
        """
        setattr(self, name, value); self.settings.setValue(name, value)
        self.buttons_shown = False
        self.apply_window_flags()

    def set_clock_width(self, width):
        """
        window.set_clock_width(width)
        Resizes the window to a square around the same centre.
        Inputs:
        width: new width, limited to MIN_SIZE and the height of the screen; float, pixels
        """
        width = round(max(MIN_SIZE, min(width, self.screen().availableGeometry().height())))
        centre = self.geometry().center()
        self.setGeometry(centre.x() - width // 2, centre.y() - width // 2, width, width)

    def button_rects(self):
        """
        rects = window.button_rects()
        Finds the corner buttons, which lie outside the round face.
        Outputs:
        rects: 'menu' at the top left and 'close' at the top right; dict of QRect
        """
        size = min(round(BUTTON_SHARE * self.width()), MAX_BUTTON)
        return dict(menu=QRect(0, 0, size, size), close=QRect(self.width() - size, 0, size, size))

    def update_mask(self):
        """
        window.update_mask()
        Limits a frameless window to the clock and its corner buttons, so clicks beside them reach what is behind.
        """
        if self.title_bar:
            self.clearMask()
            return
        region = QRegion(self.rect(), QRegion.Ellipse)
        for rect in self.button_rects().values():
            region += QRegion(rect)
        self.setMask(region)

    def show_buttons(self, shown):
        """
        window.show_buttons(shown)
        Shows or hides the corner buttons.
        Inputs:
        shown: bool
        """
        self.buttons_shown = shown and not self.title_bar
        self.update()

    def show_menu(self, position):
        """
        window.show_menu(position)
        Opens the menu.
        Inputs:
        position: where on the screen; QPoint
        """
        menu = self.make_menu(); menu.exec(position); menu.deleteLater()

    def make_menu(self):
        """
        menu = window.make_menu()
        Outputs:
        menu: the clock's menu with the current options ticked; QMenu
        """
        menu = QMenu(self)
        menu.addAction('Replay', self.replay)
        zones = menu.addMenu('Time zone'); group = QActionGroup(zones)
        choices = {"Computer's time zone": '', **COMMON_ZONES}
        if self.zone_name not in choices.values():
            choices[self.zone_name] = self.zone_name
        for city, name in choices.items():
            action = zones.addAction(city, lambda name=name: self.set_zone(name, self.offset_hours))
            action.setCheckable(True); action.setChecked(name == self.zone_name); group.addAction(action)
        zones.addSeparator(); zones.addAction('Other…', self.ask_for_zone)
        offset = menu.addMenu(f'Offset ({self.offset_hours:+d} h)' if self.offset_hours else 'Offset')
        offset.addAction('1 hour later', lambda: self.set_zone(self.zone_name, self.offset_hours + 1))
        offset.addAction('1 hour earlier', lambda: self.set_zone(self.zone_name, self.offset_hours - 1))
        offset.addAction('No offset', lambda: self.set_zone(self.zone_name, 0))
        zones.setEnabled(not self.demo); offset.setEnabled(not self.demo)
        menu.addSeparator()
        sizes = menu.addMenu('Size')
        for name, width in SIZES.items():
            sizes.addAction(name, lambda width=width: self.set_clock_width(width))
        for text, name in (('Always on top', 'on_top'), ('Show title bar', 'title_bar')):
            action = menu.addAction(text); action.setCheckable(True); action.setChecked(getattr(self, name))
            action.toggled.connect(lambda value, name=name: self.set_option(name, value))
        menu.addSeparator()
        if sys.platform.startswith('linux'):
            menu.addAction('Add to applications menu', self.add_to_menu)
        menu.addAction('Minimize', self.showMinimized)
        menu.addAction('Quit', self.close)
        return menu

    def add_to_menu(self):
        """
        window.add_to_menu()
        Adds the clock to the applications menu and tells the user the result.
        """
        try:
            entry_file = add_to_applications_menu(self.library)
        except OSError as error:
            QMessageBox.warning(self, 'Time flies', f'The clock could not be added: {error}')
            return
        QMessageBox.information(self, 'Time flies', f'"Time flies" is now in your applications menu.\n\nTo remove it, delete\n{entry_file}')

    # ---- events ----

    def is_on_rim(self, position):
        """
        on_rim = window.is_on_rim(position)
        Checks whether a drag from here resizes the clock.
        Inputs:
        position: mouse position in the window; QPointF
        Outputs:
        on_rim: bool
        """
        return not self.title_bar and self.distance_from_centre(position) > RESIZE_ZONE * self.clock_width() / 2

    def distance_from_centre(self, position):
        """
        distance = window.distance_from_centre(position)
        Inputs:
        position: mouse position in the window; QPointF
        Outputs:
        distance: pixels; float
        """
        offset = position - QPointF(self.width() / 2, self.height() / 2)
        return (offset.x() ** 2 + offset.y() ** 2) ** .5

    def mousePressEvent(self, event):
        """Handles a click on a corner button, or starts a click or drag on the face."""
        if event.button() != Qt.LeftButton:
            return
        if self.buttons_shown:
            rects = self.button_rects(); position = event.position().toPoint()
            if rects['close'].contains(position):
                self.close()
                return
            if rects['menu'].contains(position):
                self.show_menu(self.mapToGlobal(rects['menu'].bottomLeft()))
                return
        self.press = dict(position=event.position(), resize=self.is_on_rim(event.position()), dragged=False)

    def mouseMoveEvent(self, event):
        """Resizes or moves the clock during a drag, and otherwise shows the buttons and a matching pointer."""
        self.hide_buttons_timer.stop()
        if not self.buttons_shown:
            self.show_buttons(True)
        if self.press is None:
            self.setCursor(Qt.SizeAllCursor if self.is_on_rim(event.position()) else Qt.ArrowCursor)
            return
        if (event.position() - self.press['position']).manhattanLength() >= QApplication.startDragDistance():
            self.press['dragged'] = True
        if not self.press['dragged']:
            return
        if self.press['resize']:
            self.set_clock_width(2 * self.distance_from_centre(event.position()))
        elif not self.title_bar:
            # the desktop takes over the drag, and this window gets no release event
            self.press = None
            self.windowHandle().startSystemMove()

    def mouseReleaseEvent(self, event):
        """Replays the movement after a click that was not a drag."""
        if event.button() == Qt.LeftButton and self.press is not None:
            clicked = not self.press['dragged']; self.press = None
            if clicked:
                self.replay()

    def leaveEvent(self, event):
        """Hides the corner buttons a little after the mouse leaves."""
        self.hide_buttons_timer.start(BUTTON_LINGER_MS)

    def wheelEvent(self, event):
        """Resizes the clock."""
        if not self.title_bar:
            self.set_clock_width(self.width() * WHEEL_STEP ** (event.angleDelta().y() / 120))

    def contextMenuEvent(self, event):
        """Opens the menu."""
        self.show_menu(event.globalPos())

    def resizeEvent(self, event):
        """Fits the window's outline to its new size."""
        self.update_mask()

    def closeEvent(self, event):
        """Saves the size and position."""
        self.settings.setValue('geometry', self.geometry()); self.settings.sync()
        self.timer.stop()
        event.accept()

    def paintEvent(self, event):
        """Draws the clock and, when shown, the corner buttons."""
        painter = QPainter(self)
        if self.title_bar:
            painter.fillRect(self.rect(), QColor(INK))
        label = 'demo' if self.demo else zone_label(self.zone_name, self.offset_hours)
        draw_clock(painter, QPointF(self.width() / 2, self.height() / 2), self.clock_width() - 2, self.library, self.layers, label)
        if self.buttons_shown:
            painter.setRenderHint(QPainter.Antialiasing)
            for name, rect in self.button_rects().items():
                painter.setPen(Qt.NoPen); painter.setBrush(QColor(INK)); painter.drawEllipse(rect)
                painter.setPen(QPen(QColor('white'), max(1.2, rect.width() / 12), Qt.SolidLine, Qt.RoundCap))
                x, y, r = rect.x() + rect.width() / 2, rect.y() + rect.height() / 2, rect.width() * .19
                strokes = ([(-r, -r, r, r), (-r, r, r, -r)] if name == 'close'
                           else [(-r, dy, r, dy) for dy in (-r, 0, r)])
                for x0, y0, x1, y1 in strokes:
                    painter.drawLine(QPointF(x + x0, y + y0), QPointF(x + x1, y + y1))
        painter.end()


def main():
    """
    main()
    Reads the command line and runs the application until its window is closed.
    """
    parser = argparse.ArgumentParser(description='A clock whose hands are the legs and wings of a real fly.')
    parser.add_argument('--demo', action='store_true', help='go through the times that have a clip instead of showing the current time')
    parser.add_argument('--library', default=DEFAULT_LIBRARY, help='folder with the fly clips')
    args = parser.parse_args()
    if sys.platform == 'win32':
        # the taskbar shows the clock's own icon, not Python's
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(WINDOWS_APP_ID)
    app = QApplication(sys.argv[:1])
    app.setApplicationName('flyclock'); app.setApplicationDisplayName('Time flies'); app.setDesktopFileName('flyclock')
    # the clock looks the same on computers without this font
    for font_file in FONT_FOLDER.glob('*.ttf'):
        QFontDatabase.addApplicationFont(str(font_file))
    signal.signal(signal.SIGINT, signal.SIG_DFL)                        # let Ctrl+C in the terminal stop the clock
    try:
        library = ClipLibrary(args.library)
    except FileNotFoundError as error:
        sys.exit(str(error))
    app.setWindowIcon(QIcon(make_icon(library)))
    window = ClockWindow(library, QSettings('flyclock', 'flyclock'), args.demo)
    window.raise_()
    sys.exit(app.exec())


if __name__ == '__main__':
    main()
