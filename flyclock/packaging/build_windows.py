"""Packages the clock and its clips for Windows, as a folder that runs without Python and an installer made from it.

Usage: python flyclock/packaging/build_windows.py <output folder>
Run it on Windows, with the Python of an environment with only pyinstaller, PySide6-Essentials, numpy,
opencv-python-headless and tzdata, since PyInstaller may include other packages it finds. The installer also needs
Inno Setup 6 (https://jrsoftware.org/isinfo.php).
The output folder receives flyclock-windows-x86_64-setup.exe, and build files that can be deleted.
"""
import argparse
import os
import shutil
import struct
import subprocess
import sys
from pathlib import Path

PACKAGING_FOLDER = Path(__file__).resolve().parent
PACKAGE_FOLDER = PACKAGING_FOLDER.parent
REPO_FOLDER = PACKAGE_FOLDER.parent
ICON_SIZES = [16, 20, 24, 32, 40, 48, 64, 128, 256]              # pixels


def write_icon(icon_file):
    """
    write_icon(icon_file)
    Draws the clock at each of ICON_SIZES and writes them as one Windows icon.
    Inputs:
    icon_file: .ico file to write; Path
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
    for size in ICON_SIZES:
        buffer = QBuffer(); buffer.open(QBuffer.WriteOnly)
        make_icon(library, size).save(buffer, 'PNG'); pictures.append(bytes(buffer.data()))
    # the file is a header, an entry of 16 bytes for each picture, and then the pictures; a size of 256 is written as 0
    header = struct.pack('<HHH', 0, 1, len(pictures)); position = len(header) + 16 * len(pictures); entries = b''
    for size, picture in zip(ICON_SIZES, pictures):
        entries += struct.pack('<BBBBHHII', size % 256, size % 256, 0, 0, 1, 32, len(picture), position)
        position += len(picture)
    icon_file.write_bytes(header + entries + b''.join(pictures))


def find_inno_setup():
    """
    compiler = find_inno_setup()
    Outputs:
    compiler: Inno Setup's command-line compiler, ISCC.exe, or None if it is not installed; str
    """
    folders = [Path(os.environ[name], *parts) for name, parts in (
        ('LOCALAPPDATA', ['Programs']), ('ProgramFiles(x86)', []), ('ProgramFiles', [])) if name in os.environ]
    found = [folder / 'Inno Setup 6' / 'ISCC.exe' for folder in folders]
    return shutil.which('ISCC') or next((str(file) for file in found if file.exists()), None)


def main():
    """
    main()
    Reads the command line and builds the application and its installer.
    """
    parser = argparse.ArgumentParser(description='Packages the fly clock for Windows.')
    parser.add_argument('output', type=Path, help='folder for the installer and the build files')
    parser.add_argument('--version', default='1.0', help='version shown by the installer')
    args = parser.parse_args()
    compiler = find_inno_setup()
    if compiler is None:
        sys.exit('Inno Setup 6 is not installed. Get it from https://jrsoftware.org/isinfo.php')
    output = args.output.resolve(); output.mkdir(parents=True, exist_ok=True)
    icon_file = output / 'flyclock.ico'; app_folder = output / 'dist' / 'flyclock'; website = REPO_FOLDER / 'docs'

    write_icon(icon_file)
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--log-level', 'WARN', '--windowed', '--onedir',
                    '--name', 'flyclock', '--icon', str(icon_file), '--paths', str(REPO_FOLDER), '--collect-data', 'tzdata',
                    '--add-data', f'{website / "clips"}:docs/clips', '--add-data', f'{website / "config.json"}:docs',
                    '--add-data', f'{PACKAGE_FOLDER / "fonts"}:flyclock/fonts',
                    '--distpath', str(output / 'dist'), '--workpath', str(output / 'build'), '--specpath', str(output),
                    str(PACKAGING_FOLDER / 'flyclock_main.py')], check=True)
    shutil.copy(REPO_FOLDER / 'LICENSE', app_folder / 'LICENSE.txt')
    subprocess.run([compiler, '/Qp', f'/DAppFolder={app_folder}', f'/DIconFile={icon_file}', f'/DAppVersion={args.version}',
                    f'/O{output}', str(PACKAGING_FOLDER / 'flyclock.iss')], check=True)
    print(f'Wrote {output / "flyclock-windows-x86_64-setup.exe"}')


if __name__ == '__main__':
    main()
