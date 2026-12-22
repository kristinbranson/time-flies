"""Tests of how the clip library is chosen. They do not read the recordings."""
import itertools

import numpy as np
import pytest

pytest.importorskip('ufmf', reason='the ufmf module is not on the Python path')

from flyclock.build_clip_library import MIN_SEPARATION, choose_cycle, find_repeats, fit_similarity, nearby_mask, times_shown
from flyclock.clip_library import NUM_CLOCK_MINUTES, POINT_NAMES
from flyclock.timeline import hand_angles
from flyllm.config import keypointnames


def test_point_order_matches_the_data():
    assert POINT_NAMES[:len(keypointnames)] == list(keypointnames)


def test_times_shown_recovers_every_time():
    clock_minute = np.arange(NUM_CLOCK_MINUTES); rng = np.random.default_rng(0)
    hour, minute = np.array([hand_angles(m) for m in clock_minute]).T
    off = rng.uniform(-2, 2, (2, NUM_CLOCK_MINUTES))
    shown, error = times_shown((hour + off[0]) % 360, (minute + off[1]) % 360)
    assert (shown == clock_minute).all() and np.allclose(error, np.abs(off).max(0))


def test_choose_cycle_finds_the_best_way_around():
    rng = np.random.default_rng(1)
    sizes = [3, 2, 4, 3]
    costs = [rng.random(n) for n in sizes]; jumps = [rng.random((sizes[i - 1], n)) for i, n in enumerate(sizes)]

    def total(path):
        """Adds up the costs of one choice."""
        return sum(costs[i][j] + jumps[i][path[i - 1], j] for i, j in enumerate(path))

    assert tuple(choose_cycle(costs, jumps)) == min(itertools.product(*map(range, sizes)), key=total)


def test_find_repeats_drops_the_worse_of_two_near_landings():
    sources = np.array([[1, 1000], [2, 1000], [1, 1000 + MIN_SEPARATION - 1], [2, 1000 + MIN_SEPARATION]])
    assert find_repeats(sources, np.array([1., 1., 2., 2.])) == [2]


def test_nearby_mask():
    flags = np.zeros((20, 1), bool); flags[10] = True
    assert np.flatnonzero(nearby_mask(flags, 5, 20, 2, 0)[:, 0]).tolist() == [3, 4, 5, 6, 7]


@pytest.mark.parametrize('flip', [1, -1])
def test_fit_similarity(flip):
    source = np.random.default_rng(2).normal(size=(10, 2)); angle = .7
    linear = 3 * np.array([[np.cos(angle), -np.sin(angle)], [np.sin(angle), np.cos(angle)]]) @ np.diag([1, flip])
    transform, error = fit_similarity(source, source @ linear.T + [5, -2])
    assert np.allclose(transform, np.column_stack((linear, [5, -2]))) and error < 1e-9
