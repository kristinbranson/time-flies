"""Packages the clock and its clips for a Mac, as an application that runs without Python in a disk image.

Usage: python flyclock/packaging/build_mac.py <output folder>
Run it on a Mac, with the Python of an environment with only pyinstaller, PySide6-Essentials, numpy,
'opencv-python-headless<5' and tzdata, since PyInstaller may include other packages it finds. OpenCV 5 needs a newer
macOS than MIN_MACOS. The application is for the kind of processor of the Mac that builds it.
The output folder receives flyclock-mac-<processor>.dmg, and build files that can be deleted.
.github/workflows/mac.yml runs this on GitHub.
"""
import argparse
import platform
import plistlib
import shutil
import subprocess
import sys
from pathlib import Path

from draw_icons import REPO_FOLDER, draw_icons

PACKAGING_FOLDER = Path(__file__).resolve().parent
APP_NAME = 'Time flies'
BUNDLE_ID = 'io.github.kristinbranson.time-flies'               # identifies the clock to macOS, so it must not change
MIN_MACOS = '15.0'                # the oldest that the workflow tries
ICON_SIZES = [16, 32, 128, 256, 512]                             # points; each is also drawn at twice the pixels


def write_icon(icon_file):
    """
    write_icon(icon_file)
    Draws the clock at each of ICON_SIZES and writes them as one Mac icon.
    Inputs:
    icon_file: .icns file to write; Path
    """
    folder = icon_file.with_suffix('.iconset'); folder.mkdir(exist_ok=True)
    names = {f'icon_{size}x{size}{suffix}.png': size * scale for size in ICON_SIZES for suffix, scale in (('', 1), ('@2x', 2))}
    for name, picture in zip(names, draw_icons(list(names.values()))):
        (folder / name).write_bytes(picture)
    subprocess.run(['iconutil', '--convert', 'icns', '--output', str(icon_file), str(folder)], check=True)


def main():
    """
    main()
    Reads the command line and builds the application and its disk image.
    """
    parser = argparse.ArgumentParser(description='Packages the fly clock for a Mac.')
    parser.add_argument('output', type=Path, help='folder for the disk image and the build files')
    parser.add_argument('--version', default='1.1', help='version of the application')
    args = parser.parse_args()
    output = args.output.resolve(); output.mkdir(parents=True, exist_ok=True)
    icon_file = output / 'flyclock.icns'; app = output / 'dist' / f'{APP_NAME}.app'; website = REPO_FOLDER / 'docs'

    write_icon(icon_file)
    subprocess.run([sys.executable, '-m', 'PyInstaller', '--noconfirm', '--clean', '--log-level', 'WARN', '--windowed', '--onedir',
                    '--name', APP_NAME, '--icon', str(icon_file), '--osx-bundle-identifier', BUNDLE_ID,
                    '--paths', str(REPO_FOLDER), '--collect-data', 'tzdata',
                    '--add-data', f'{website / "clips"}:docs/clips', '--add-data', f'{website / "config.json"}:docs',
                    '--add-data', f'{REPO_FOLDER / "flyclock" / "fonts"}:flyclock/fonts', '--add-data', f'{REPO_FOLDER / "LICENSE"}:.',
                    '--distpath', str(output / 'dist'), '--workpath', str(output / 'build'), '--specpath', str(output),
                    str(PACKAGING_FOLDER / 'flyclock_main.py')], check=True)
    info_file = app / 'Contents' / 'Info.plist'; info = plistlib.loads(info_file.read_bytes())
    info.update(CFBundleShortVersionString=args.version, CFBundleVersion=args.version, LSMinimumSystemVersion=MIN_MACOS)
    info_file.write_bytes(plistlib.dumps(info))
    # the change broke the signature. This one names no developer, but Apple's processors run nothing without one
    subprocess.run(['codesign', '--force', '--sign', '-', str(app)], check=True)

    image_folder = output / 'image'; shutil.rmtree(image_folder, ignore_errors=True); image_folder.mkdir()
    shutil.copytree(app, image_folder / app.name, symlinks=True)
    (image_folder / 'Applications').symlink_to('/Applications')         # to drag the clock onto
    image = output / f'flyclock-mac-{platform.machine()}.dmg'
    subprocess.run(['hdiutil', 'create', '-volname', APP_NAME, '-srcfolder', str(image_folder), '-format', 'UDZO', '-ov', str(image)], check=True)
    print(f'Wrote {image}')


if __name__ == '__main__':
    main()
