"""Synthetic wearable data generator.

Model per person, per day (all SIMULATED):

    reading = personal mean
            + AR(1) normal noise (spread = person's own day-to-day sd)
            + response * (cold_sensitivity * cold_load + smog_sensitivity * smog_load)
            + sleep-debt effect

Deliberate "anti-circularity" features:
  * cold effect lingers into the next day (the scorer does not know this),
  * the response is noisy day to day (some cold days show no change),
  * random poor-sleep nights create high-strain days with NO weather cause,
  * one persona is a near non-responder.
"""
import math

import numpy as np
import pandas as pd

from personas import Persona


def cold_load(weather: pd.DataFrame) -> np.ndarray:
    """Physiological cold exposure: sudden 24h drop + a cold overnight low, with 40% carry-over."""
    prev = weather["tmean"].shift(1).fillna(weather["tmean"])
    drop = (prev - weather["tmean"]).clip(lower=0)
    base = drop / 3.0 + (13.0 - weather["tmin"]).clip(lower=0) / 5.0
    lagged = base.shift(1).fillna(0.0)
    return (base + 0.4 * lagged).to_numpy()


def smog_load(weather: pd.DataFrame) -> np.ndarray:
    """0 at/below PM2.5 = 60 ug/m3 (India's 24h standard), rising with log of the excess."""
    return np.log(weather["pm25"].clip(lower=1) / 60.0).clip(lower=0).to_numpy()


def _ar1(rng: np.random.Generator, n: int, phi: float = 0.4) -> np.ndarray:
    """Unit-variance AR(1) noise so consecutive days are slightly correlated."""
    e = np.empty(n)
    e[0] = rng.normal()
    for i in range(1, n):
        e[i] = phi * e[i - 1] + math.sqrt(1 - phi ** 2) * rng.normal()
    return e


def generate_persona(p: Persona, weather: pd.DataFrame, seed: int) -> pd.DataFrame:
    n = len(weather)
    rng = np.random.default_rng(seed)

    cold, smog = cold_load(weather), smog_load(weather)
    resp = np.clip(rng.normal(1.0, 0.35, n), 0, None)   # day-to-day variability in reaction

    # sleep: normal, with occasional very bad nights
    sleep = rng.normal(p.sleep, p.sleep_sd, n)
    bad = rng.random(n) < p.poor_sleep_prob
    sleep[bad] = rng.normal(p.sleep - 2.5, 0.4, bad.sum())
    sleep = np.clip(sleep, 3.0, 10.0)
    debt = np.clip(p.sleep - sleep, 0, None)             # hours short of own norm

    hr = (p.hr + p.hr_sd * _ar1(rng, n)
          + resp * (p.cold_hr * cold + p.smog_hr * smog) + 1.0 * debt)
    hrv_ln = (p.hrv_ln + p.hrv_ln_sd * _ar1(rng, n)
              - resp * (p.cold_hrv_ln * cold + p.smog_hrv_ln * smog) - 0.05 * debt)
    sbp = (p.sbp + p.sbp_sd * _ar1(rng, n)
           + resp * (p.cold_sbp * cold + p.smog_sbp * smog) + 1.2 * debt)
    dbp = (p.dbp + p.dbp_sd * _ar1(rng, n)
           + 0.5 * resp * (p.cold_sbp * cold + p.smog_sbp * smog) + 0.6 * debt)

    return pd.DataFrame({
        "date": weather["date"].values,
        "user_id": p.user_id,
        "resting_hr": np.round(hr, 1),
        "hrv_rmssd": np.round(np.exp(hrv_ln), 1),
        "bp_sys": np.round(sbp, 0),
        "bp_dia": np.round(dbp, 0),
        "sleep_hours": np.round(sleep, 1),
    })


def generate_all(personas, weather: pd.DataFrame, seed: int = 7) -> pd.DataFrame:
    parts = [generate_persona(p, weather, seed + 101 * i) for i, p in enumerate(personas)]
    return pd.concat(parts, ignore_index=True)


def to_post_payloads(readings: pd.DataFrame, hour: str = "07:00:00") -> list:
    """Shape rows like the planned POST /readings body, ready for the upload script."""
    out = []
    for r in readings.itertuples(index=False):
        out.append({
            "user_id": r.user_id,
            "timestamp": f"{pd.Timestamp(r.date).date()}T{hour}",
            "resting_hr": float(r.resting_hr),
            "hrv": float(r.hrv_rmssd),
            "bp_sys": int(r.bp_sys),
            "bp_dia": int(r.bp_dia),
            "sleep_hours": float(r.sleep_hours),
        })
    return out
