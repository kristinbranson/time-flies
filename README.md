# Time flies

<p align="center">
  <a href="https://kristinbranson.github.io/time-flies/"><img src="docs/demo_large.gif" width="400" alt="The clock at its large size, going through four times"></a>
  <a href="https://kristinbranson.github.io/time-flies/"><img src="docs/demo_medium.gif" width="200" alt="The clock at a medium size, with fewer numbers"></a>
  <a href="https://kristinbranson.github.io/time-flies/"><img src="docs/demo_small.gif" width="100" alt="The clock at a small size, with only the hands marked"></a>
</p>

A clock based on the tracked pose of fruit flies. Each minute, a new clip of a fly will play (one-tenth speed) and pause with the fly in a pose that indicates the time. Click the clock to see the movement again. 

[![See the clock](https://img.shields.io/badge/See_the_clock-e5383b?style=for-the-badge)](https://kristinbranson.github.io/time-flies/)

[See a demo](https://kristinbranson.github.io/time-flies/?demo) that goes through many times quickly.

- The flies are *Drosophila melanogaster*, filmed from above at 150 frames per second in the [Branson lab](https://www.janelia.org/lab/branson-lab) at Janelia. They walk in groups of about 10 in a round arena 5 cm across. In many of the videos, we are using optogenetics to activate neurons involved in social behavior, so you will see courtship and aggression behaviors. 
- **Recording system:** Data were recorded in the Fly Disco: Robie AA, Taylor AL, Schretter CE, Kabra M, Branson K (2024).
  [The Fly Disco: Hardware and software for optogenetics and fine-grained fly behavior analysis](https://doi.org/10.1101/2024.11.04.621948). bioRxiv.
- **Data set:** This collection of videos was first put together for the **MABe 2022 challenge on behavior representation learning**: [MABe22: A Multi-Species Multi-Task Benchmark for Learned Representations of Behavior](https://arxiv.org/abs/2207.10553), ICML 2023. The augmented dataset is available on [huggingface](https://doi.org/10.57967/hf/9656). The clips come from its `usertrain_v3.npz`.
- **Tracking software:** Flies were tracked using [APT](https://github.com/kristinbranson/APT). The labeled training dataset is available [here](https://research.janelia.org/bransonlab/multifly/), and details are in the [Fly Disco paper](https://doi.org/10.1101/2024.11.04.621948).

## Get the clock

### Browser version

- Click here: https://kristinbranson.github.io/time-flies/ to open the page. 
- In Chrome or Edge, click **Pop out** to open the clock in a small window that stays on top of your other windows.
- Click the arrow at the bottom to hide the settings, and the one in the corner to show them again.

> **Known issue:** In Firefox on Android, the clock shows the dots and hands but not the fly. This is a [Firefox bug](https://bugzilla.mozilla.org/show_bug.cgi?id=1526207) that Mozilla has fixed in its test version. Until the fix reaches regular Firefox, use Chrome or the Android app below.

### Python 

- Clone this repo
- Requires conda
- From within the `time-flies` directory, run:
```
conda env create -f environment.yml
conda activate time-flies
python -m flyclock.app
```

### Linux binary (64-bit)

Requires a 64-bit Linux desktop about as new as Ubuntu 22.04 (glibc 2.35 or newer). It does not need Python.

1. Open a terminal in the folder where you want to keep the clock, then download and unpack it. The download is 280 MB, and takes up about 530 MB once unpacked.
     ```
     wget https://github.com/kristinbranson/time-flies/releases/latest/download/flyclock-linux-x86_64.tar.gz
     tar -xzf flyclock-linux-x86_64.tar.gz
     ```

2. Start the clock:
     ```
     ./flyclock/flyclock
     ```

     You can also open the `flyclock` folder in your file manager and double-click `flyclock`.

3. Optional: to start the clock from your applications menu, right-click it and choose **Add to applications menu**.

### Windows app (64-bit)

Requires 64-bit Windows 10 (version 1809 or newer) or Windows 11. It does not need Python or an administrator.

1. Download [flyclock-windows-x86_64-setup.exe](https://github.com/kristinbranson/time-flies/releases/latest/download/flyclock-windows-x86_64-setup.exe) (210 MB) and open it. The clock takes up about 400 MB once installed.
2. The installer is not signed, so Windows may say that it protected your PC. To continue, click **More info**, then **Run anyway**.
3. Start **Time flies** from the Start menu. Right-click the clock for the time zone, always on top, and more.

To remove it, uninstall **Time flies** in Windows Settings, under **Apps**.

### Mac app (beta)

This is a beta: it starts and draws correctly in automatic tests, but nobody has tried it by hand on a Mac yet. Please [report any problems](https://github.com/kristinbranson/time-flies/issues).

Requires macOS 15 or newer. It does not need Python.

> **Note:** The Intel version has been tested on macOS 15. It has not been confirmed on macOS 26, because the test machine we used has a problem of its own.

1. Download the version for your Mac. To see which one you need, choose **About This Mac** in the Apple menu.
     - **Apple M1 or newer:** [flyclock-mac-arm64.dmg](https://github.com/kristinbranson/time-flies/releases/latest/download/flyclock-mac-arm64.dmg) (240 MB)
     - **Intel:** [flyclock-mac-x86_64.dmg](https://github.com/kristinbranson/time-flies/releases/latest/download/flyclock-mac-x86_64.dmg) (220 MB)
2. Open the download and drag **Time flies** onto **Applications**. The clock takes up about 340 MB once installed.
3. Open **Time flies** from Applications. It is not signed by an Apple developer, so macOS will block it the first time. In the message, click **Done**, not **Move to Trash**.
4. Open **System Settings**, then **Privacy & Security**, and scroll down to **Security**. Next to the line about Time flies, click **Open Anyway**, and confirm with your password. The button is there only for about an hour after you tried to open the clock, so if you do not see it, open the clock again first.
5. Right-click the clock for the time zone, always on top, and more.

To remove it, drag **Time flies** from Applications to the Trash.

### Android app

Requires Android 8 or newer with an up-to-date Android System WebView. It works without a network and asks for no permissions.

1. On the phone or tablet, download [flyclock-android.apk](https://github.com/kristinbranson/time-flies/releases/latest/download/flyclock-android.apk) (141 MB) and open it.
2. It is not from the Play Store, so Android asks you to allow installing apps from your browser or file manager. It may also warn that it does not know the developer.
3. Start **Time flies**. Touch the clock to see the fly move again and to show the time zone controls. The screen stays on while the device charges.

To update it, install the new version over the old one. To remove it, uninstall **Time flies** like any other app.


## About the code

### Repo contents

- `docs/`: the finished website
- `flyclock/web/`: source of the website
- `flyclock/android/`: what the Android app adds to the website, which it shows from its own copy
- `flyclock/`: a desktop clock in Python for Windows, Mac and Linux, and the scripts that make the clips and the website
- `tests/`: tests

### Run the website on your computer

```
python -m http.server --bind 127.0.0.1 --directory docs
```

Then open http://localhost:8000.

### Run the desktop clock from the code

```
conda env create -f environment.yml
conda activate time-flies
python -m flyclock.app
```

`python -m flyclock.app --demo` runs through many times without waiting. 

`flyclock/packaging/build_app.sh` (Linux), `flyclock/packaging/build_windows.py` (Windows) and `flyclock/packaging/build_mac.py` (Mac) package it with its clips to run without Python. Each lists what it needs at the top.

`flyclock/packaging/build_android.py` packages the website as the Android app. The **Android application** workflow on GitHub runs it and tries the app on simulated devices.

### Make the clips and the website

`flyclock/build_clip_library.py` finds the clips. It needs the tracked movements above, and the videos, which are not shared here.
`flyclock/clip_library.py` describes the format of the clips. This makes the website from them:

```
python -m flyclock.build_web docs --library <folder of original clips>
```

After a change to only the page itself, copy `flyclock/web/` to `docs/`.

Colors, sizes and timing come from `flyclock/face.py` and `flyclock/timeline.py`, for both the desktop clock and the website.

### Unit tests

```
python -m pytest tests
```

`environment.yml` includes what the tests need.

## License

The code is under the [Janelia Open-Source Software License](LICENSE), which is the 3-clause BSD license. The video clips in `docs/clips` are under the [Creative Commons Attribution 4.0 license](https://creativecommons.org/licenses/by/4.0/) (CC BY 4.0). The font is [Lato](https://www.latofonts.com), under the SIL Open Font License in `flyclock/fonts`.

## Credits
This was 100% vibe-coded by Kristin Branson. 
