"""Run with:  python tests/test_pipeline.py   (or pytest, if you have it)"""
import os
import sys

import numpy as np
import pandas as pd

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from generator import generate_all
from personas import PERSONAS
from scorer import MIN_DAYS, score_day, score_timeline
from weather import demo_cold_snap

SNAP = set(range(28, 34))
SMOG = set(range(12, 15))
SEEDS = range(1, 11)


def _scores(seed):
    wx = demo_cold_snap(seed=1)
    rd = generate_all(PERSONAS, wx, seed=seed)
    out = {}
    for p in PERSONAS:
        r = rd[rd.user_id == p.user_id].drop(columns="user_id")
        out[p.user_id] = score_timeline(r, wx, p.profile)
    return out


def _mean(res, days):
    v = [d["score"] for i, d in enumerate(res) if i in days and d["status"] == "ok"]
    return float(np.mean(v))


def test_generator_is_deterministic():
    wx = demo_cold_snap(seed=1)
    a = generate_all(PERSONAS, wx, seed=3)
    b = generate_all(PERSONAS, wx, seed=3)
    assert a.equals(b)


def test_first_days_are_calibrating_then_scored():
    res = _scores(7)["riya_25"]
    assert all(d["status"] == "calibrating" and d["score"] is None for d in res[:MIN_DAYS])
    assert all(d["status"] == "ok" for d in res[MIN_DAYS:])


def test_hypertensive_reacts_most_and_nonresponder_least():
    snap = {p.user_id: [] for p in PERSONAS}
    for s in SEEDS:
        sc = _scores(s)
        for uid, res in sc.items():
            snap[uid].append(_mean(res, SNAP))
    m = {k: float(np.mean(v)) for k, v in snap.items()}
    assert m["suresh_60"] > m["riya_25"] + 1.5, m
    assert m["suresh_60"] > m["meera_52"] + 1.5, m
    assert m["meera_52"] < 3.0, m          # non-responder stays Normal on average


def test_smoker_reacts_to_smog_only_days():
    gain = []
    for s in SEEDS:
        res = _scores(s)["anil_45"]
        gain.append(_mean(res, SMOG) - _mean(res, set(range(15, 28))))
    assert np.mean(gain) > 1.0, gain


def test_scorer_survives_flat_history():
    """A perfectly flat history must not create giant z-scores (sd floors)."""
    hist = pd.DataFrame({"resting_hr": [60.0] * 10, "hrv_rmssd": [50.0] * 10,
                         "bp_sys": [120.0] * 10, "sleep_hours": [7.0] * 10})
    today = {"resting_hr": 61.0, "hrv_rmssd": 49.0, "bp_sys": 121.0, "sleep_hours": 7.0}
    env = {"tmean": 18, "tmin": 12, "prev_tmean": 18, "pm25": 40}
    res = score_day(hist, today, env, {"age": 30})
    assert res["status"] == "ok" and res["level"] == "Normal", res


def test_scorer_does_not_import_generator():
    src = open(os.path.join(os.path.dirname(__file__), "..", "scorer.py")).read()
    imports = [l for l in src.splitlines() if l.startswith(("import ", "from "))]
    assert not any("generator" in l or "personas" in l for l in imports), imports


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("PASS", name)
