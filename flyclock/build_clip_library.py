"""Builds the fly clips for all 720 clock times from recorded flies. Run it with: python -m flyclock.build_clip_library

It first searches the tracking data for poses in which two limbs show a time ("landings"), then chooses one landing per
time, then cuts the clips from the source movies. The environment variable FLYCLOCK_TRACKING_FILE gives the tracking data,
which also lists the folders of the movies. Neither is in this repository. The script needs the flyllm package of
AnimalPoseForecasting and a ufmf movie reader (ufmf.py) on the Python path, and the ffmpeg program.

A pose here is a fly seen from above, turned so its head is up, centred on its thorax, in thorax lengths.
"""
import argparse
import os
import pickle
import struct
import zipfile
from multiprocessing import Pool
from pathlib import Path

import cv2
import h5py
import numpy as np
from ufmf import FlyMovieEmulator

from flyclock.clip_library import FACE_RADIUS, LIMB_TIPS, NUM_CLOCK_MINUTES, POINT_NAMES, clip_stem, write_clip
from flyllm.config import keypointnames
from flyllm.features import body_centric_kp

DATA_FILE = os.environ.get('FLYCLOCK_TRACKING_FILE', 'tracking.npz')          # tracked flies; an uncompressed .npz file
NUM_WORKERS = 40
BLOCK_FRAMES = 3000               # recorded frames searched at a time
ARENA_RADIUS = 25.3               # distance from the arena's centre at which its wall begins, mm

# requirements of every landing
MAX_ERROR_DEG = 2.5               # largest angle error of each hand
BAD_TRACKING_MARGIN = 150         # recorded frames avoided on each side of a BadTracking stretch
MAX_TIP_STEP = 1.5                # largest plausible movement of a limb tip in one recorded frame, thorax lengths
MIN_LEAD, MAX_LEAD, LEAD_STEP = 60, 104, 2           # recorded frames of movement before the landing
LEADS = np.arange(MIN_LEAD, MAX_LEAD + 1, LEAD_STEP)

# Preferences. Other flies in view count neither for nor against a landing. Each preference adds to the cost of a landing, and the landing with the lowest cost is preferred.
MAX_REACH_RATIO = .9              # the hour limb should reach at most this fraction of the minute limb's reach
LONG_HOUR_COST = 10.              # cost when it reaches farther, plus the same again per unit of ratio above MAX_REACH_RATIO
BEST_REACH_RATIO, REACH_RATIO_COST = .75, 3.         # cost per unit of ratio above the best ratio
CURLED_COST = 5.                  # abdomen tip less than MIN_ABDOMEN_REACH behind the thorax centre
MIN_ABDOMEN_REACH = 1.
WALL_COST = .2                    # the arena's wall reaches the centre of the face at the landing; 0 when it is outside the face.
                                  # Small, since the wall may be in view: it only decides between similar landings
HIDDEN_COST = 1.                  # the tip of a leg that is a hand is under the body
BODY_HALF_WIDTH = .45             # thorax lengths
SIMILAR_COLOR_COST = 1.           # the hands are close together and their colours are neighbours in COLOR_ORDER
CLOSE_HANDS_DEG = 30.
STICK_OUT_COST, BEST_STICK_OUT = 1.5, 1.3            # cost per unit that the hands' reach / the other legs' reach is below the best
ERROR_COST = .3                   # both hands exact: 0; MAX_ERROR_DEG: this
JUMP_COST = 3.                    # mean distance of the points from the previous clip's last pose, thorax lengths

COLOR_ORDER = ['right front leg', 'right middle leg', 'right back leg', 'right wing', 'left wing', 'left back leg',
               'left middle leg', 'left front leg']                      # around the rainbow, which is circular
CANDIDATES_PER_TIME = 40
MIN_SEPARATION = 450              # recorded frames between two clips of one fly
IMPOSSIBLE = 1e6

IMAGE_SIZE = 360                  # width of the clip pictures, pixels
# index in the movies' pixel tracking of each point: wing tips, 17 body and leg points, outer wing points
TRACKING_ORDER = [19, 17, *range(17), 18, 20]
MAX_FIT_ERROR = .01               # largest distance between the pixel tracking and the pose, thorax lengths

LIMB_NAMES = list(LIMB_TIPS)
TIPS = [keypointnames.index(tip) for tip in LIMB_TIPS.values()]
LEGS = [i for i, name in enumerate(LIMB_NAMES) if 'leg' in name]
BASE, LEFT_FRONT, RIGHT_FRONT, HEAD, TAIL = (keypointnames.index(name) for name in (
    'base_thorax', 'left_front_thorax', 'right_front_thorax', 'antennae_midpoint', 'tip_abdomen'))


def open_array(name):
    """
    array = open_array(name)
    Memory-maps one uncompressed array inside DATA_FILE, so only the parts used are read.
    Inputs:
    name: name of the array; str
    Outputs:
    array: the read-only array; np.memmap
    """
    info = zipfile.ZipFile(DATA_FILE).getinfo(name + '.npy')
    with open(DATA_FILE, 'rb') as f:
        f.seek(info.header_offset)
        name_length, extra_length = struct.unpack('<HH', f.read(30)[26:30])
        f.seek(info.header_offset + 30 + name_length + extra_length)
        version = np.lib.format.read_magic(f)
        read = np.lib.format.read_array_header_1_0 if version == (1, 0) else np.lib.format.read_array_header_2_0
        shape, fortran, dtype = read(f)
        return np.memmap(DATA_FILE, dtype=dtype, mode='r', offset=f.tell(), shape=shape, order='F' if fortran else 'C')


def upright_pose(raw, thorax_length=None):
    """
    pose, thorax_length = upright_pose(raw, thorax_length=None)
    Turns a tracked fly into poses.
    Inputs:
    raw: tracked points; points x 2 x frames, mm
    thorax_length: length to divide by, mm, or None for the median over these frames
    Outputs:
    pose: points x 2 x frames, thorax lengths
    thorax_length: the length used; float, mm
    """
    pose = body_centric_kp(raw)[0][..., 0]
    base = pose[BASE]                                                     # 2 x frames
    if thorax_length is None:
        thorax_length = float(np.nanmedian(np.hypot(*base)))
    # the origin of body_centric_kp is the front of the thorax; its x axis points to the fly's left
    return (pose - base / 2) / thorax_length * np.array([-1, 1])[None, :, None], thorax_length


def nearby_mask(flags, start, stop, margin, first):
    """
    near = nearby_mask(flags, start, stop, margin, first)
    Finds the frames that have a flagged frame within a margin.
    Inputs:
    flags: frames x flies, bool; its first row is frame number `first`
    start, stop: range of frames wanted; ints
    margin: frames on each side; int
    first: frame number of the first row of flags; int
    Outputs:
    near: (stop - start) x flies, bool
    """
    count = np.concatenate((np.zeros((1, flags.shape[1]), int), flags.cumsum(0)))
    at = np.arange(start, stop) - first
    return count[np.minimum(at + margin + 1, len(flags))] > count[np.maximum(at - margin, 0)]


def times_shown(hour_direction, minute_direction):
    """
    clock_minute, error = times_shown(hour_direction, minute_direction)
    Finds the time that two directions show best: the nearest minute, then the nearest hour given that minute.
    Inputs:
    hour_direction, minute_direction: degrees clockwise from 12; arrays of one shape
    Outputs:
    clock_minute: minutes since 12:00; same shape, int
    error: larger angle error of the two; same shape, degrees
    """
    minute = np.round(minute_direction / 6)
    minute_error = np.abs(minute_direction - 6 * minute); minute = minute % 60
    hour = np.round((hour_direction - minute / 2) / 30)
    hour_error = np.abs(hour_direction - minute / 2 - 30 * hour)
    return (hour % 12 * 60 + minute).astype(int), np.maximum(hour_error, minute_error)


def find_landings(start):
    """
    landings = find_landings(start)
    Finds the best landing for each time, fly and pair of limbs in one block of the recording.
    Inputs:
    start: first frame of the block; int
    Outputs:
    landings: 'clock_minute', 'cost', 'frame' (index in the data), 'fly', 'hour_limb', 'minute_limb', 'thorax_length',
        'error', 'ratio' and flags 'curled', 'crowded', 'wall', 'hidden'; dict of arrays of one length
    """
    stop = start + BLOCK_FRAMES
    keypoints = np.array(open_array('X')[:len(keypointnames), :, start:stop])             # points x 2 x frames x flies
    ids, movie_frame, video = (np.array(open_array(name)[start:stop]) for name in ('ids', 'frames', 'videoidx'))
    # the last category of y is BadTracking
    first = max(0, start - BAD_TRACKING_MARGIN)
    bad = nearby_mask(np.array(open_array('y')[-1, first:stop + BAD_TRACKING_MARGIN]) == 1, start, stop, BAD_TRACKING_MARGIN, first)
    continuous = np.r_[False, (np.diff(movie_frame[:, 0]) == 1) & (np.diff(video[:, 0]) == 0)]
    frame_idx = np.arange(BLOCK_FRAMES); found = []
    for fly in range(keypoints.shape[3]):
        raw = keypoints[..., fly]
        usable = np.isfinite(raw).all((0, 1)) & ~bad[:, fly]
        if usable.sum() < MAX_LEAD:
            continue
        pose, thorax_length = upright_pose(raw)
        tips = pose[TIPS]                                                                 # limbs x 2 x frames
        direction = np.degrees(np.arctan2(tips[:, 0], tips[:, 1])) % 360; reach = np.hypot(tips[:, 0], tips[:, 1])
        tip_step = np.r_[0, np.nan_to_num(np.linalg.norm(np.diff(tips, axis=2), axis=1), nan=np.inf).max(0)]
        good_step = usable & continuous & np.r_[False, np.diff(ids[:, fly]) == 0] & (tip_step < MAX_TIP_STEP)
        # enough good steps in a row must end at the landing
        long_enough = frame_idx - np.maximum.accumulate(np.where(good_step, -1, frame_idx)) >= MAX_LEAD

        # costs that do not depend on which limbs are the hands; each has one value per frame
        centre = (raw[BASE] + (raw[LEFT_FRONT] + raw[RIGHT_FRONT]) / 2) / 2               # 2 x frames, mm
        others = np.delete(keypoints, fly, 3)
        nearest = np.nan_to_num(np.sqrt(((others - centre[None, :, :, None]) ** 2).sum(1)), nan=np.inf).min((0, 2)) / thorax_length
        # nearest that another fly comes during the longest clip that ends at each frame
        padded = np.r_[np.full(MAX_LEAD, np.inf), nearest]
        nearest_in_clip = np.lib.stride_tricks.sliding_window_view(padded, MAX_LEAD + 1).min(1)
        crowded = nearest_in_clip < FACE_RADIUS
        wall = np.clip(1 - (ARENA_RADIUS - np.hypot(*centre)) / thorax_length / FACE_RADIUS, 0, 1)
        curled = pose[TAIL, 1] > -MIN_ABDOMEN_REACH
        frame_cost = WALL_COST * wall + CURLED_COST * curled
        under_body = (np.abs(tips[:, 0]) < BODY_HALF_WIDTH) & (tips[:, 1] < pose[HEAD, 1]) & (tips[:, 1] > pose[TAIL, 1])
        under_body[[i for i in range(len(TIPS)) if i not in LEGS]] = False

        for h in range(len(TIPS)):
            for m in range(len(TIPS)):
                if h == m:
                    continue
                stick_out = np.minimum(reach[h], reach[m]) / reach[[leg for leg in LEGS if leg not in (h, m)]].max(0)
                t = np.flatnonzero(long_enough & (stick_out > 1))
                clock_minute, error = times_shown(direction[h, t], direction[m, t])
                keep = error <= MAX_ERROR_DEG
                t, clock_minute, error = t[keep], clock_minute[keep], error[keep]
                if not len(t):
                    continue
                ratio = reach[h, t] / reach[m, t]; hidden = under_body[h, t] | under_body[m, t]
                apart = np.abs((direction[h, t] - direction[m, t] + 180) % 360 - 180)
                color_steps = abs(COLOR_ORDER.index(LIMB_NAMES[h]) - COLOR_ORDER.index(LIMB_NAMES[m]))
                similar = (apart < CLOSE_HANDS_DEG) & (color_steps in (1, len(COLOR_ORDER) - 1))
                too_long = ratio > MAX_REACH_RATIO
                cost = (frame_cost[t] + HIDDEN_COST * hidden + SIMILAR_COLOR_COST * similar + ERROR_COST * error / MAX_ERROR_DEG
                        + STICK_OUT_COST * np.maximum(BEST_STICK_OUT - stick_out[t], 0)
                        + REACH_RATIO_COST * np.maximum(ratio - BEST_REACH_RATIO, 0)
                        + LONG_HOUR_COST * too_long * (1 + ratio - MAX_REACH_RATIO))
                # keep the best frame for each time
                order = np.lexsort((cost, clock_minute))
                best = order[np.r_[True, np.diff(clock_minute[order]) != 0]]
                found.append(dict(clock_minute=clock_minute[best], cost=cost[best], frame=start + t[best], fly=np.full(len(best), fly),
                                  hour_limb=np.full(len(best), h), minute_limb=np.full(len(best), m),
                                  thorax_length=np.full(len(best), thorax_length), error=error[best], ratio=ratio[best],
                                  curled=curled[t][best], crowded=crowded[t][best], wall=wall[t][best] > 0, hidden=hidden[best]))
    return {name: np.concatenate([f[name] for f in found]) for name in found[0]} if found else {}


def load_clip_poses(landing):
    """
    poses = load_clip_poses(landing)
    Reads the poses of the longest clip that ends at a landing.
    Inputs:
    landing: with 'frame', 'fly' and 'thorax_length'; dict
    Outputs:
    poses: points x 2 x (MAX_LEAD + 1), thorax lengths, without the outer wing points
    """
    raw = np.array(open_array('X')[:len(keypointnames), :, landing['frame'] - MAX_LEAD:landing['frame'] + 1, landing['fly']])
    return upright_pose(raw, landing['thorax_length'])[0]


def load_end_poses(landing):
    """
    end_poses = load_end_poses(landing)
    Reads the poses at which a clip can start, and its last pose.
    Inputs:
    landing: with 'frame', 'fly' and 'thorax_length'; dict
    Outputs:
    end_poses: points x 2 x (LEADS, then the landing), float32, thorax lengths
    """
    return load_clip_poses(landing)[..., [*(MAX_LEAD - LEADS), MAX_LEAD]].astype(np.float32)


def jump_costs(starts, ends):
    """
    jump, lead = jump_costs(starts, ends)
    Computes how far the fly would jump between consecutive clips, with the best clip start.
    Inputs:
    starts: poses at the possible starts of each clip; clips x points x 2 x possible leads
    ends: last poses of each previous clip; previous clips x points x 2
    Outputs:
    jump: mean distance of the points; previous clips x clips, thorax lengths
    lead: index of the best start; previous clips x clips, int
    """
    distance = np.linalg.norm(ends[:, None, :, :, None] - starts[None], axis=3).mean(2)   # previous clips x clips x leads
    return distance.min(2), distance.argmin(2)


def choose_cycle(costs, jumps):
    """
    chosen = choose_cycle(costs, jumps)
    Chooses one candidate per time, so that the sum of their costs and of the jumps around the clock is smallest.
    Inputs:
    costs: cost of each candidate; list over times of arrays of candidates
    jumps: cost of each change to time i from the time before it, and to time 0 from the last;
        list over times of arrays, previous candidates x candidates
    Outputs:
    chosen: index of the candidate chosen for each time; list of ints
    """
    # for each candidate at time 0, find the best way around the clock that starts and ends with it
    total = np.where(np.eye(len(costs[0]), dtype=bool), costs[0], np.inf)                 # candidates at time 0 x candidates now
    back = []
    for cost, jump in zip(costs[1:], jumps[1:]):
        through = total[:, :, None] + jump[None]                                          # first x previous x now
        back.append(through.argmin(1)); total = through.min(1) + cost
    closing = total + jumps[0].T                                                          # first x last
    first, last = np.unravel_index(closing.argmin(), closing.shape)
    chosen = [last]
    for pointers in back[::-1]:
        chosen.append(pointers[first, chosen[-1]])
    return [int(j) for j in chosen[::-1]]


def find_repeats(sources, chosen_costs):
    """
    repeats = find_repeats(sources, chosen_costs)
    Finds chosen landings that show the same movement as a better one.
    Inputs:
    sources: fly identity and data frame of each chosen landing; times x 2, int
    chosen_costs: their costs; array over times
    Outputs:
    repeats: times whose landing should be replaced; list of ints
    """
    repeats = set()
    order = np.lexsort((sources[:, 1], sources[:, 0]))
    for a, b in zip(order[:-1], order[1:]):
        if sources[a, 0] == sources[b, 0] and sources[b, 1] - sources[a, 1] < MIN_SEPARATION:
            repeats.add(int(a if chosen_costs[a] > chosen_costs[b] else b))
    return sorted(repeats)


def choose_landings(pool):
    """
    chosen = choose_landings(pool)
    Searches the recording and chooses one landing per time.
    Inputs:
    pool: worker processes; multiprocessing Pool
    Outputs:
    chosen: landing for each time, as in find_landings but with single values, and with 'lead' (recorded frames of
        movement), 'jump', 'num_candidates' and 'source' (video, fly identity, movie frame); list of dicts
    """
    num_frames = open_array('X').shape[2]
    # blocks overlap by the longest movement, so that none is missed at their borders
    starts = [*range(0, num_frames - BLOCK_FRAMES, BLOCK_FRAMES - MAX_LEAD), num_frames - BLOCK_FRAMES]
    blocks = [block for block in pool.imap_unordered(find_landings, starts, chunksize=4) if block]
    found = {name: np.concatenate([block[name] for block in blocks]) for name in blocks[0]}
    ids = open_array('ids')
    candidates = []                                                                       # list over times of lists of landings
    order = np.lexsort((found['cost'], found['clock_minute']))
    groups = np.split(order, np.searchsorted(found['clock_minute'][order], np.arange(1, NUM_CLOCK_MINUTES)))
    for clock_minute, group in enumerate(groups):
        assert len(group), f'no landing for {clip_stem(clock_minute)}'
        kept = []
        for i in group:
            landing = {name: values[i].item() for name, values in found.items()}
            # skip a landing next to a better one of the same fly
            if all(other['fly'] != landing['fly'] or abs(other['frame'] - landing['frame']) >= MIN_SEPARATION for other in kept):
                kept.append(dict(landing, num_candidates=len(group), identity=int(ids[landing['frame'], landing['fly']])))
            if len(kept) == CANDIDATES_PER_TIME:
                break
        candidates.append(kept)
    print(f"{len(order)} landings; candidates per time: median {np.median([len(g) for g in groups]):.0f}, fewest {min(len(g) for g in groups)}", flush=True)

    flat = [landing for kept in candidates for landing in kept]
    poses = np.array(pool.map(load_end_poses, flat, chunksize=100))                       # landings x points x 2 x (starts, then landing)
    poses = np.split(poses, np.cumsum([len(kept) for kept in candidates])[:-1])
    print('poses read', flush=True)
    steps = pool.starmap(jump_costs, ((poses[i][..., :-1], poses[i - 1][..., -1]) for i in range(NUM_CLOCK_MINUTES)), chunksize=4)
    costs = [np.array([landing['cost'] for landing in kept]) for kept in candidates]
    print('choosing', flush=True)
    while True:
        picks = choose_cycle(costs, [JUMP_COST * jump for jump, _ in steps])
        chosen = [candidates[i][j] for i, j in enumerate(picks)]
        repeats = find_repeats(np.array([[c['identity'], c['frame']] for c in chosen]), np.array([c['cost'] for c in chosen]))
        # a time whose other candidates are used up keeps its repeat
        repeats = [i for i in repeats if (costs[i] < IMPOSSIBLE).sum() > 1]
        if not repeats:
            break
        for i in repeats:
            costs[i][picks[i]] = IMPOSSIBLE
    video, movie_frame = open_array('videoidx'), open_array('frames')
    for i, (landing, j) in enumerate(zip(chosen, picks)):
        jump, lead = steps[i]; previous = picks[i - 1]
        landing.update(lead=int(LEADS[lead[previous, j]]), jump=float(jump[previous, j]),
                       source=(int(video[landing['frame'], 0]), landing['identity'], int(movie_frame[landing['frame'], 0])))
    return chosen


def fit_similarity(source, target):
    """
    transform, rms_error = fit_similarity(source, target)
    Fits the rotation, uniform scale, shift and, if it fits better, reflection that map one set of points to another.
    Inputs:
    source, target: matching points; points x 2
    Outputs:
    transform: matrix such that target = transform[:, :2] @ source + transform[:, 2]; 2 x 3
    rms_error: root mean square distance after fitting, in target units; float
    """
    best = None
    for flip in (1, -1):
        # points as complex numbers, so that rotation and scale are one complex factor
        a, b = ((points - points.mean(0)) @ [1, 1j] for points in (source * [1, flip], target))
        z = np.vdot(a, b) / np.vdot(a, a)
        linear = np.array([[z.real, -z.imag], [z.imag, z.real]]) @ np.diag([1, flip])
        shift = target.mean(0) - linear @ source.mean(0)
        error = np.sqrt(np.mean(np.sum((source @ linear.T + shift - target) ** 2, 1)))
        if best is None or error < best[1]:
            best = np.column_stack((linear, shift)), error
    return best


def cut_clips(job):
    """
    results = cut_clips(job)
    Cuts clips from one movie and writes them to the library.
    Inputs:
    job: 'expdir' (experiment folder), 'folder' (library folder) and 'landings' (with 'clock_minute'); dict
    Outputs:
    results: 'clock_minute' and 'fit_error' of each clip; the clip was not written if fit_error is above
        MAX_FIT_ERROR; list of dicts
    """
    cv2.setNumThreads(1)
    movie = FlyMovieEmulator(os.path.join(job['expdir'], 'movie.ufmf')); results = []
    num_points = len(keypointnames); half = IMAGE_SIZE / 2
    to_image = np.array([[half / FACE_RADIUS, 0, half], [0, -half / FACE_RADIUS, half], [0, 0, 1]])
    with h5py.File(os.path.join(job['expdir'], 'apt.trk'), 'r') as f:
        for landing in job['landings']:
            poses = load_clip_poses(landing)[..., MAX_LEAD - landing['lead']:].transpose(2, 0, 1)                  # frames x points x 2
            frames = np.arange(landing['source'][2] - landing['lead'], landing['source'][2] + 1)
            # the pixel tracking numbers flies differently, so find the fly whose points fit best
            best = dict(error=np.inf)
            for target in range(f['pTrk'].shape[0]):
                track = f[f['pTrk'][target, 0]]                                           # frames x 2 x tracked points
                first = frames[0] - (int(f['startframes'][target, 0]) - 1)
                if first < 0 or first + len(frames) > len(track):
                    continue
                # the tracking counts pixels from 1
                pixels = np.asarray(track[first:first + len(frames)]).transpose(0, 2, 1)[:, TRACKING_ORDER] - 1    # frames x points x 2
                error = np.mean([fit_similarity(pixels[k, :num_points], poses[k])[1] for k in (0, len(frames) // 2, -1)])
                if error < best['error']:
                    best = dict(error=error, pixels=pixels)
            if best['error'] <= MAX_FIT_ERROR:
                images, all_poses = [], []
                for k, frame in enumerate(frames):
                    transform, error = fit_similarity(best['pixels'][k, :num_points], poses[k])
                    best['error'] = max(best['error'], error)
                    all_poses.append(best['pixels'][k] @ transform[:, :2].T + transform[:, 2])
                    warp = (to_image @ np.vstack((transform, [0, 0, 1])))[:2]
                    image = np.asarray(movie.get_frame(int(frame))[0], np.float32).squeeze()
                    images.append(cv2.warpAffine(image, warp, (IMAGE_SIZE, IMAGE_SIZE), flags=cv2.INTER_CUBIC,
                                                 borderMode=cv2.BORDER_REPLICATE).clip(0, 255).astype(np.uint8))
                if best['error'] <= MAX_FIT_ERROR:
                    write_clip(job['folder'], landing['clock_minute'], np.array(images), np.array(all_poses),
                               LIMB_NAMES[landing['hour_limb']], LIMB_NAMES[landing['minute_limb']])
            results.append(dict(clock_minute=landing['clock_minute'], fit_error=float(best['error'])))
    return results


def print_summary(chosen):
    """
    print_summary(chosen)
    Prints how well the chosen landings meet the preferences.
    Inputs:
    chosen: from choose_landings; list of dicts
    """
    errors, ratios, jumps = (np.array([c[name] for c in chosen]) for name in ('error', 'ratio', 'jump'))
    print(f'larger angle error: median {np.median(errors):.2f}, largest {errors.max():.2f} degrees')
    print(f'jump from the clip before: median {np.median(jumps):.2f}, largest {jumps.max():.2f} thorax lengths')
    flags = {f'hour limb reaches above {MAX_REACH_RATIO} of the minute limb': ratios > MAX_REACH_RATIO}
    flags.update({text: np.array([c[name] for c in chosen]) for text, name in (
        ('curled abdomen', 'curled'), ('another fly in view', 'crowded'), ('wall in view', 'wall'), ('hand leg under the body', 'hidden'))})
    for text, flag in flags.items():
        times = ' '.join(clip_stem(i) for i in np.flatnonzero(flag)[:25])
        print(f'{text}: {flag.sum()} times. {times}{" ..." if flag.sum() > 25 else ""}')
    for hand in ('hour_limb', 'minute_limb'):
        counts = np.bincount([c[hand] for c in chosen], minlength=len(LIMB_NAMES))
        print(hand, dict(zip(LIMB_NAMES, counts.tolist())))


def main():
    """
    main()
    Reads the command line and builds the library.
    """
    parser = argparse.ArgumentParser(description='Builds the fly clips for all 720 clock times.')
    parser.add_argument('landings_file', type=Path, help='.pkl file of the chosen landings; made if it does not exist, and otherwise used')
    parser.add_argument('--library', type=Path, help='folder to write the clips to; without it, only the landings are chosen')
    args = parser.parse_args()
    with Pool(NUM_WORKERS) as pool:
        if args.landings_file.exists():
            with open(args.landings_file, 'rb') as f:
                chosen = pickle.load(f)
        else:
            chosen = choose_landings(pool)
            with open(args.landings_file, 'wb') as f:
                pickle.dump(chosen, f)
        print_summary(chosen)
        if args.library is None:
            return
        args.library.mkdir(parents=True, exist_ok=True)
        # one job per few clips of one movie
        expdirs = np.asarray(open_array('expdirs')).ravel(); jobs = []
        for video in sorted({c['source'][0] for c in chosen}):
            landings = [c for c in chosen if c['source'][0] == video]
            jobs += [dict(expdir=str(expdirs[video]), folder=args.library, landings=landings[k:k + 5]) for k in range(0, len(landings), 5)]
        results = sum(pool.imap_unordered(cut_clips, jobs, chunksize=1), [])
    failed = [clip_stem(r['clock_minute']) for r in results if r['fit_error'] > MAX_FIT_ERROR]
    print(f'{len(results) - len(failed)} clips written to {args.library}; not written because the movie did not match: {failed}')


if __name__ == '__main__':
    main()
