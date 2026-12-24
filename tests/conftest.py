import numpy as np
import pandas as pd
import pytest


@pytest.fixture
def marche():
    """Marché synthétique (marche aléatoire) : 3 000 bougies horaires, séance 9 h 30 - 16 h."""
    rng = np.random.default_rng(42)
    jours = pd.bdate_range("2024-01-01", periods=500, tz="America/Toronto")
    idx = pd.DatetimeIndex([d + pd.Timedelta(hours=9, minutes=30) + pd.Timedelta(hours=k)
                            for d in jours for k in range(6)])
    c = 100 * np.exp(np.cumsum(rng.normal(0, 0.005, len(idx))))
    o = np.concatenate([[100], c[:-1]]) * (1 + rng.normal(0, 0.001, len(idx)))
    h = np.maximum(o, c) * (1 + rng.uniform(0, 0.003, len(idx)))
    l = np.minimum(o, c) * (1 - rng.uniform(0, 0.003, len(idx)))
    v = rng.integers(1_000, 10_000, len(idx)).astype(float)
    return pd.DataFrame({"o": o, "h": h, "l": l, "c": c, "v": v}, index=idx)
