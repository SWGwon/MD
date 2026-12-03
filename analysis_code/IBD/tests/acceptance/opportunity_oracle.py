"""Integer integration in prompt-time coordinates (not the backend lag sweep)."""

import numpy as np


def intersection(*sets):
    if any(not len(s) for s in sets):
        return np.empty((0, 2), np.int64)
    edges = np.unique(np.concatenate([s.ravel() for s in sets]))
    inside = np.ones(len(edges) - 1, bool)
    for s in sets:
        inside &= np.searchsorted(s.ravel(), edges[:-1], side="right") % 2 == 1
    return np.column_stack([edges[:-1][inside], edges[1:][inside]])


def area(a, b, low, high):
    """Integrate the moving delayed-window clean length across prompt time.

    The length is linear between all shifted delayed endpoints; trapezoids
    therefore give an exact integer twice-area. No subtraction of large squares.
    """
    if not len(a) or not len(b):
        return 0
    edges = np.unique(np.r_[a.ravel(), b.ravel() - low, b.ravel() - high])
    edges = edges[(a[0, 0] <= edges) & (edges <= a[-1, 1])]
    prefix = np.r_[0, np.cumsum(b[:, 1] - b[:, 0])]

    def cdf(t):
        idx = np.searchsorted(b[:, 0], t, side="right") - 1
        k = np.maximum(idx, 0)
        return np.where(idx < 0, 0, prefix[k] + np.minimum(t - b[k, 0], b[k, 1] - b[k, 0]))

    width = cdf(edges + high) - cdf(edges + low)
    inside = np.searchsorted(a.ravel(), edges[:-1], side="right") % 2 == 1
    terms = np.diff(edges)[inside] * (width[1:] + width[:-1])[inside]
    # Current blocks are <=60s and dt width <=195us, well within signed int64.
    assert (int(a[-1, 1]) - int(a[0, 0])) * (high - low) * 2 < 2**63
    return int(terms.sum()) / 2 / 1e18
