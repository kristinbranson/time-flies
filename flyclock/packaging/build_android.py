"""Packages the clock's website and its clips as an Android application that needs no network.

Usage: python flyclock/packaging/build_android.py <output folder>
It needs only Python, a Java development kit, and Android's SDK with its build tools and a platform, in the folder that the
environment variable ANDROID_HOME names.
The output folder receives flyclock-android.apk, and build files that can be deleted.
.github/workflows/android.yml runs this on GitHub.

Android installs only signed applications, and an update only if its key is that of the installed version. Without
--keystore, the key is a new one made for trying the application out, so the next version could not replace it.
"""
import argparse
import os
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

REPO_FOLDER = Path(__file__).resolve().parent.parent.parent
WEBSITE_FOLDER = REPO_FOLDER / 'docs'
ANDROID_FOLDER = REPO_FOLDER / 'flyclock' / 'android'
WEBSITE_FILES = ['index.html', '*.js', 'style.css', 'config.json', 'icon.png', 'fonts/*', 'clips/*']
MIN_ANDROID = 26                  # Android 8; the oldest with icons that take the launcher's shape
TARGET_ANDROID = 36               # Android 16; the version whose behavior the application expects
TEST_KEY = ['-alias', 'test', '-storepass', 'android', '-keypass', 'android']
# the launcher cuts the edges off, so the clock is drawn smaller than the whole icon
ICON = '''<adaptive-icon xmlns:android="http://schemas.android.com/apk/res/android">
  <background android:drawable="@android:color/black"/>
  <foreground><inset android:drawable="@drawable/clock" android:inset="19%"/></foreground>
</adaptive-icon>
'''


def write_website(folder):
    """
    write_website(folder)
    Copies the website and adds what differs in the application, app.css and app.js.
    Inputs:
    folder: receives the files, replacing any that exist; Path
    """
    shutil.rmtree(folder, ignore_errors=True)
    for pattern in WEBSITE_FILES:
        for file in WEBSITE_FOLDER.glob(pattern):
            copy = folder / file.relative_to(WEBSITE_FOLDER); copy.parent.mkdir(parents=True, exist_ok=True); shutil.copy(file, copy)
    for name in ('app.css', 'app.js'):
        shutil.copy(ANDROID_FOLDER / name, folder / name)
    page = (folder / 'index.html').read_text(encoding='utf-8')
    if page.count('</head>') != 1:
        sys.exit('index.html has no </head> to add app.css and app.js before')
    added = '<link rel="stylesheet" href="app.css">\n<script type="module" src="app.js"></script>\n</head>'
    (folder / 'index.html').write_text(page.replace('</head>', added), encoding='utf-8')


def write_resources(folder):
    """
    write_resources(folder)
    Writes the icon.
    Inputs:
    folder: receives Android's resource folders, replacing any that exist; Path
    """
    shutil.rmtree(folder, ignore_errors=True)
    for name in ('drawable-nodpi', 'mipmap-anydpi-v26'):
        (folder / name).mkdir(parents=True)
    shutil.copy(WEBSITE_FOLDER / 'icon.png', folder / 'drawable-nodpi' / 'clock.png')
    (folder / 'mipmap-anydpi-v26' / 'icon.xml').write_text(ICON)


def find_sdk():
    """
    tools, platform = find_sdk()
    Outputs:
    tools: folder of the newest build tools; Path
    platform: android.jar of the newest platform; Path
    """
    sdk = Path(os.environ.get('ANDROID_HOME', 'ANDROID_HOME is not set'))
    # names with more than numbers are of test versions and extensions
    found = {folder: {tuple(int(part) for part in match[1].split('.')): path for path in sdk.glob(f'{folder}/*')
                      if (match := re.fullmatch(r'(?:android-)?(\d+(?:\.\d+)*)', path.name))} for folder in ('build-tools', 'platforms')}
    if not found['build-tools'] or max(found['platforms'], default=(0,)) < (TARGET_ANDROID,):
        sys.exit(f"Android's SDK needs build-tools and platforms;android-{TARGET_ANDROID} or newer: {sdk}")
    tools, platform = (versions[max(versions)] for versions in found.values())
    return tools, platform / 'android.jar'


def main():
    """
    main()
    Reads the command line and builds the application.
    """
    parser = argparse.ArgumentParser(description='Packages the clock for Android.')
    parser.add_argument('output', type=Path, help='folder for the application and the build files')
    parser.add_argument('--version', default='1.1', help='version of the application, such as 1.1')
    parser.add_argument('--keystore', type=Path, help='file with the key that signs the application; its password is read from the environment variable KEYSTORE_PASSWORD')
    args = parser.parse_args()
    tools, platform = find_sdk()
    output = args.output.resolve(); output.mkdir(parents=True, exist_ok=True)
    script = '.bat' if os.name == 'nt' else ''
    run = lambda *command: subprocess.run([str(part) for part in command], check=True)

    write_website(output / 'assets'); write_resources(output / 'res')
    major, minor = (int(part) for part in args.version.split('.'))
    unsigned = output / 'unsigned.apk'; aligned = output / 'aligned.apk'; classes = output / 'classes'
    run(tools / 'aapt2', 'compile', '--dir', output / 'res', '-o', output / 'res.zip')
    run(tools / 'aapt2', 'link', '-o', unsigned, '-I', platform, '--manifest', ANDROID_FOLDER / 'AndroidManifest.xml', '-A', output / 'assets',
        '--min-sdk-version', MIN_ANDROID, '--target-sdk-version', TARGET_ANDROID,
        '--version-code', 100 * major + minor, '--version-name', args.version, output / 'res.zip')
    shutil.rmtree(classes, ignore_errors=True)
    run('javac', '-Xlint:all,-options,-deprecation', '-source', 11, '-target', 11, '-encoding', 'UTF-8', '-classpath', platform, '-d', classes, ANDROID_FOLDER / 'MainActivity.java')
    run(tools / f'd8{script}', '--release', '--lib', platform, '--min-api', MIN_ANDROID, '--output', output, *classes.rglob('*.class'))
    with zipfile.ZipFile(unsigned, 'a', zipfile.ZIP_DEFLATED) as package:
        package.write(output / 'classes.dex', 'classes.dex')
    run(tools / 'zipalign', '-f', 4, unsigned, aligned)

    if args.keystore:
        signing = ['--ks', args.keystore, '--ks-pass', 'env:KEYSTORE_PASSWORD']
    else:
        test_keystore = output / 'test.keystore'; test_keystore.unlink(missing_ok=True)
        run('keytool', '-genkeypair', '-keystore', test_keystore, *TEST_KEY, '-keyalg', 'RSA', '-keysize', 2048, '-validity', 10000, '-dname', 'CN=Time flies test')
        signing = ['--ks', test_keystore, '--ks-pass', 'pass:android']
    application = output / 'flyclock-android.apk'
    run(tools / f'apksigner{script}', 'sign', *signing, '--out', application, aligned)
    print(f'Wrote {application}, {application.stat().st_size / 1e6:.0f} MB')


if __name__ == '__main__':
    main()
