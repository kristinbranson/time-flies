# Time flies

<img src="docs/icon.png" width="200" align="right" alt="A round clock with a fly in the middle, whose legs point to the time">

A clock whose hands are the legs and wings of real flies.

**[See the clock](https://kristinbranson.github.io/time-flies/)**, or [go through many times quickly](https://kristinbranson.github.io/time-flies/?demo).

Each of the 720 times on the clock has its own video clip of a fly, which pauses just when one of the fly's limbs points to
the hour and another to the minute. The hour hand is the wider one. Clips play at one-tenth speed and end as their minute
begins. Click the clock to see the movement again. The colored dots are 21 points on the fly's body that were tracked in
the video.

## Get the clock

- **Website:** https://kristinbranson.github.io/time-flies/
- **Linux:** [download the desktop clock](https://github.com/kristinbranson/time-flies/releases/latest) (280 MB), unpack it and open
  `flyclock`. It is a round clock that can stay on top of other windows. Right-click it for its options.

## Where the flies come from

The flies are *Drosophila melanogaster*, filmed from above at 150 frames per second in the
[Branson lab](https://www.janelia.org/lab/branson-lab) at Janelia. They walk in groups of about 10 in a round arena 5 cm across, so other
flies and the arena's wall often come into view. The clips were chosen by searching 6.6 hours of these recordings.

- **Recording system:** the Fly Disco. Robie AA, Taylor AL, Schretter CE, Kabra M, Branson K (2024).
  [The Fly Disco: Hardware and software for optogenetics and fine-grained fly behavior analysis](https://doi.org/10.1101/2024.11.04.621948). bioRxiv.
- **Tracked movements:** [Augmented MABe 2022 Fly Behavior Data](https://doi.org/10.57967/hf/9656) on Hugging Face, under a CC BY 4.0
  license. The clips come from its `usertrain_v3.npz`.
- **Tracking software:** [APT](https://github.com/kristinbranson/APT).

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

## Run the desktop clock from the code

```
conda env create -f environment.yml
conda activate time-flies
python -m flyclock.app
```

It uses the website's clips in `docs/`. Add `--demo` to go through all the times without waiting.

`flyclock/packaging/build_app.sh` packages it with its clips to run without Python.

## Make the clips and the website

`flyclock/build_clip_library.py` finds the clips. It needs the tracked movements above, and the videos, which are not shared here.
`flyclock/clip_library.py` describes the format of the clips. This makes the website from them:

```
python -m flyclock.build_web docs --library <folder of original clips>
```

After a change to only the page itself, copy `flyclock/web/` to `docs/`.

Colors, sizes and timing come from `flyclock/face.py` and `flyclock/timeline.py`, for both the desktop clock and the website.

## Test

```
python -m pytest tests
```

`environment.yml` includes what the tests need.

## License

The code is under the [MIT License](LICENSE). That license does not cover the video clips in `docs/clips`. The font is
[Lato](https://www.latofonts.com), under the SIL Open Font License in `flyclock/fonts`.
