#!/bin/bash
# Packages the clock and its clips as a folder that runs without Python, and compresses it to one .tar.gz file.
# Usage: build_app.sh <python> <output folder>
#   <python>: Python of an environment with only pyinstaller, PySide6-Essentials, numpy and opencv-python-headless,
#             since PyInstaller may include other packages it finds
#   <output folder>: receives flyclock-linux-x86_64.tar.gz, and build files that can be deleted
set -euo pipefail
python=$1
output=$(realpath -m "$2")
package=$(realpath "$(dirname "$0")/..")
website=$(realpath "$package/../docs")
name=flyclock-linux-x86_64

mkdir -p "$output"
"$python" -m PyInstaller --noconfirm --clean --log-level WARN --windowed --onedir --name flyclock \
    --paths "$(dirname "$package")" \
    --add-data "$website/clips:docs/clips" --add-data "$website/config.json:docs" --add-data "$package/fonts:flyclock/fonts" \
    --distpath "$output/dist" --workpath "$output/build" --specpath "$output" \
    "$package/packaging/flyclock_main.py"
# Libraries of a conda Python contain its folder, which can name the user. Overwrite it with x's of the same length;
# the packaged clock does not use it.
export PYTHON_PREFIX=$(dirname "$(dirname "$(readlink -f "$python")")")
if [[ $PYTHON_PREFIX != /usr ]]; then
    grep -rlaF "$PYTHON_PREFIX" "$output/dist/flyclock" | while IFS= read -r file; do
        perl -pi -e 'BEGIN { binmode ARGV; $new = "/" . "x" x (length($ENV{PYTHON_PREFIX}) - 1) } s/\Q$ENV{PYTHON_PREFIX}\E/$new/g' "$file"
    done
fi
cp "$package/packaging/README.txt" "$package/../LICENSE" "$output/dist/flyclock/"
tar -C "$output/dist" --owner=0 --group=0 --numeric-owner -czf "$output/$name.tar.gz" flyclock
du -sh "$output/dist/flyclock" "$output/$name.tar.gz"
