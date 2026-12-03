import numpy as np

from .opportunity_oracle import area


def test_integer_prompt_integral_against_rational_polygons():
    from .test_statistics import rectangle_band

    rng = np.random.default_rng(707)
    for _ in range(100):
        a = np.sort(rng.choice(1000, 12, replace=False)).reshape(-1, 2).astype(np.int64)
        b = np.sort(rng.choice(1000, 14, replace=False)).reshape(-1, 2).astype(np.int64)
        exact = sum(rectangle_band((*x, *y), 16, 80) for x in a.tolist() for y in b.tolist())
        assert area(a, b, 16, 80) == float(exact) / 1e18
        assert area(a + 10**15, b + 10**15, 16, 80) == float(exact) / 1e18
