"""Adds the clock to the applications menu of a Linux desktop."""
import os
import sys
from pathlib import Path

from PySide6.QtCore import QPointF, Qt
from PySide6.QtGui import QPainter, QPixmap

from flyclock.face import draw_clock

ICON_SIZE = 256                   # pixels
ICON_CLOCK_MINUTE = 608           # the icon shows 10:08
LANDED_SEC = 60.                  # long enough after a clip starts for its hands to be drawn


def make_icon(library, size=ICON_SIZE):
    """
    icon = make_icon(library, size=ICON_SIZE)
    Draws the clock as an icon.
    Inputs:
    library: source of the clips; ClipLibrary
    size: width and height; int, pixels
    Outputs:
    icon: QPixmap with a transparent background
    """
    icon = QPixmap(size, size); icon.fill(Qt.transparent)
    painter = QPainter(icon)
    draw_clock(painter, QPointF(size / 2, size / 2), size - 2, library,
               [dict(clock_minute=ICON_CLOCK_MINUTE, elapsed=LANDED_SEC, weight=1.)])
    painter.end()
    return icon


def launch_command():
    """
    command = launch_command()
    Finds the command that starts this clock again, whether it is the packaged application or run from its source.
    Outputs:
    command: program and arguments; list of str
    """
    if getattr(sys, 'frozen', False):
        return [sys.executable]
    return ['env', f'PYTHONPATH={Path(__file__).resolve().parent.parent}', sys.executable, '-m', 'flyclock.app']


def add_to_applications_menu(library):
    """
    entry_file = add_to_applications_menu(library)
    Writes flyclock.desktop and flyclock.png to the user's applications folder, replacing any that exist. Deleting them
    removes the clock from the menu.
    Inputs:
    library: source of the clips, for the icon; ClipLibrary
    Outputs:
    entry_file: the .desktop file; Path
    """
    folder = Path(os.environ.get('XDG_DATA_HOME') or Path.home() / '.local' / 'share') / 'applications'
    folder.mkdir(parents=True, exist_ok=True)
    icon_file = folder / 'flyclock.png'; make_icon(library).save(str(icon_file))
    # inside quotes, these characters need a backslash, which the file format itself doubles; % is doubled
    escaped = [''.join('\\\\' + c if c in '"`$\\' else c for c in part).replace('%', '%%') for part in launch_command()]
    entry_file = folder / 'flyclock.desktop'
    entry_file.write_text('\n'.join([
        '[Desktop Entry]', 'Type=Application', 'Name=Time flies', 'Comment=A clock whose hands are the legs and wings of a real fly',
        'Exec=' + ' '.join(f'"{part}"' for part in escaped), f'Icon={icon_file}', 'Categories=Utility;Clock;', 'StartupWMClass=flyclock', '']))
    return entry_file
