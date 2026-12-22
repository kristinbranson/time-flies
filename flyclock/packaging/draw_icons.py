"""Draws the clock's icon for the Windows and Mac applications."""
import os
import sys
from pathlib import Path

REPO_FOLDER = Path(__file__).resolve().parents[2]


def draw_icons(sizes):
    """
    pictures = draw_icons(sizes)
    Draws the clock at several sizes. Call it only once, since it starts a Qt application.
    Inputs:
    sizes: widths; list of ints, pixels
    Outputs:
    pictures: contents of a .png file for each size; list of bytes
    """
    os.environ['QT_QPA_PLATFORM'] = 'offscreen'
    sys.path.insert(0, str(REPO_FOLDER))
    from PySide6.QtCore import QBuffer
    from PySide6.QtGui import QFontDatabase
    from PySide6.QtWidgets import QApplication
    from flyclock.app import DEFAULT_LIBRARY, FONT_FOLDER
    from flyclock.clip_library import ClipLibrary
    from flyclock.launcher import make_icon

    app = QApplication([])                                              # drawing needs one to exist
    for font_file in FONT_FOLDER.glob('*.ttf'):
        QFontDatabase.addApplicationFont(str(font_file))
    library = ClipLibrary(DEFAULT_LIBRARY); pictures = []
    for size in sizes:
        buffer = QBuffer(); buffer.open(QBuffer.WriteOnly)
        make_icon(library, size).save(buffer, 'PNG'); pictures.append(bytes(buffer.data()))
    return pictures
