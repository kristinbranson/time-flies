# Time flies

<img src="docs/icon.png" width="200" align="right" alt="A round clock with a fly in the middle, whose legs point to the time">

A clock whose hands are the legs and wings of real flies.

**[See the clock](https://kristinbranson.github.io/time-flies/)**, or [go through many times quickly](https://kristinbranson.github.io/time-flies/?demo).

Before each minute, a clip of a walking, grooming or resting fly plays at one-tenth speed. It stops in a pose where one limb
points to the hour and another to the minute. Every one of the 720 times has its own clip. The coloured dots are body
parts that were tracked in the video. Click the clock to see the movement again.

## What is here

- `docs/`: the finished website
- `flyclock/web/`: source of the website
- `flyclock/`: a desktop clock in Python for Linux, and the scripts that make the clips and the website
- `tests/`: tests

## Run the website on your computer

```
python -m http.server --bind 127.0.0.1 --directory docs
```

Then open http://localhost:8000.

## Desktop clock

The desktop clock is a round window that can stay on top of others. It needs a folder of clips that is not in this repository.

```
conda env create -f environment.yml
conda activate time-flies
python -m flyclock.app --library <folder of clips>
```

`flyclock/packaging/build_app.sh` packages it with its clips to run without Python.

## Make the clips and the website

`flyclock/build_clip_library.py` finds the clips in tracked videos of flies, which are not in this repository.
`flyclock/clip_library.py` describes the format of the clips. This makes the website from them:

```
python -m flyclock.build_web docs
```

Colours, sizes and timing come from `flyclock/face.py` and `flyclock/timeline.py`, for both the desktop clock and the website.

## Test

```
python -m pytest tests
```

`environment.yml` includes what the tests need.

The font is [Lato](https://www.latofonts.com), under the SIL Open Font License in `flyclock/fonts`.
