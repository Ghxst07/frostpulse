"""Explainable Compound Winter Risk score. No training, no fitted parameters.

Wellness-awareness signal only; NOT a diagnosis.

Pure function interface so it drops straight into a Lambda:

    result = score_day(history_df, today_row, env, profile)

    history_df : this user's PREVIOUS days (columns resting_hr, hrv_rmssd, bp_sys, sleep_hours)
    today_row  : dict/Series with the same columns for today
    env        : {"tmean", "tmin", "prev_tmean", "pm25"}
    profile    : optional {"age", "hypertension", "smoker", "cardiac_history"}
"""
import math

import numpy as np
import pandas as pd

# ---- settings (all set by judgment; tune against the demo personas) -------------------
WINDOW = 14            # days of history used for the baseline
MIN_DAYS = 7           # below this the user is "Calibrating" and gets no score
Z_CAP = 4.0            # one wild value can't dominate
SD_PRIOR_WEIGHT = 5    # pseudo-days of population spread blended into each personal sd

POP_SD = {"hr": 3.0, "hrv_ln": 0.15, "sbp": 5.0}      # typical within-person day-to-day spread
SD_FLOOR = {"hr": 2.0, "hrv_ln": 0.10, "sbp": 3.0}    # stops tiny sd -> giant z-scores

W = {"hr": 0.8, "hrv": 0.8, "bp": 1.0, "sleep": 0.3,   # body signals
     "cold": 0.22, "smog": 0.15, "compound": 0.10}     # environment (scaled by vulnerability)

BANDS = (3.0, 6.0)     # Normal < 3 <= Elevated < 6 <= High (~2 and ~4 sigma of the body-signal noise)
SMOG_REF_PM25 = 60.0   # ug/m3, India's 24h standard


def vulnerability(profile) -> float:
    """Same weather matters more for people with known risk factors."""
    profile = profile or {}
    m = 1.0
    if profile.get("age", 0) >= 55:
        m += 0.3
    if profile.get("hypertension"):
        m += 0.4
    if profile.get("smoker"):
        m += 0.2
    if profile.get("cardiac_history"):
        m += 0.5
    return m


def level_for(score: float) -> str:
    if score >= BANDS[1]:
        return "High"
    if score >= BANDS[0]:
        return "Elevated"
    return "Normal"


def _baseline(values, pop_sd: float, floor: float):
    """Median and MAD-based sd: robust, so a multi-day cold snap doesn't drag the baseline up."""
    v = np.asarray(values, dtype=float)
    med = float(np.median(v))
    mad_sd = 1.4826 * float(np.median(np.abs(v - med)))
    n = len(v)
    sd = math.sqrt((n * mad_sd ** 2 + SD_PRIOR_WEIGHT * pop_sd ** 2) / (n + SD_PRIOR_WEIGHT))
    return med, max(sd, floor)


def _cap(z: float) -> float:
    """Signed and capped. Better-than-usual readings offset worse ones, which stops ordinary
    day-to-day noise from piling up into false alarms."""
    return float(min(max(z, -Z_CAP), Z_CAP))


def cold_index(env: dict) -> float:
    drop = max(0.0, env["prev_tmean"] - env["tmean"])
    return drop / 4.0 + max(0.0, 9.0 - env["tmin"]) / 5.0


def smog_index(env: dict) -> float:
    return max(0.0, math.log(max(env["pm25"], 1.0) / SMOG_REF_PM25))


def score_day(history: pd.DataFrame, today, env: dict, profile=None) -> dict:
    hist = history.tail(WINDOW)
    n = len(hist)
    base_env = {"tmean": env["tmean"], "tmin": env["tmin"], "pm25": env["pm25"],
                "temp_drop": round(max(0.0, env["prev_tmean"] - env["tmean"]), 1)}
    if n < MIN_DAYS:
        return {"status": "calibrating", "days_of_history": n, "days_needed": MIN_DAYS,
                "score": None, "level": "Calibrating", "factors": [], "env": base_env}

    hr_med, hr_sd = _baseline(hist["resting_hr"], POP_SD["hr"], SD_FLOOR["hr"])
    hrv_med, hrv_sd = _baseline(np.log(hist["hrv_rmssd"]), POP_SD["hrv_ln"], SD_FLOOR["hrv_ln"])
    sbp_med, sbp_sd = _baseline(hist["bp_sys"], POP_SD["sbp"], SD_FLOOR["sbp"])
    sleep_med = float(np.median(hist["sleep_hours"]))

    hr, hrv, sbp, sleep = (today["resting_hr"], today["hrv_rmssd"],
                           today["bp_sys"], today["sleep_hours"])

    z_hr = (hr - hr_med) / hr_sd
    z_hrv = -(math.log(hrv) - hrv_med) / hrv_sd          # LOWER hrv = more strain
    z_bp = (sbp - sbp_med) / sbp_sd
    sleep_short = min(max((sleep_med - sleep) / 1.5, 0.0), 3.0)

    cold, smog = cold_index(env), smog_index(env)
    vul = vulnerability(profile)

    parts = {
        "Resting heart rate": (W["hr"] * _cap(z_hr),
                               f"{hr:.0f} bpm vs your usual {hr_med:.0f}"),
        "HRV": (W["hrv"] * _cap(z_hrv),
                f"{hrv:.0f} ms vs your usual {math.exp(hrv_med):.0f}"),
        "Blood pressure": (W["bp"] * _cap(z_bp),
                           f"{sbp:.0f} mmHg vs your usual {sbp_med:.0f}"),
        "Short sleep": (W["sleep"] * sleep_short,
                        f"{sleep:.1f} h vs your usual {sleep_med:.1f}"),
        "Cold": (vul * W["cold"] * cold,
                 f"{base_env['temp_drop']} C drop in 24h, overnight low {env['tmin']:.0f} C"),
        "Smog (PM2.5)": (vul * W["smog"] * smog,
                         f"PM2.5 {env['pm25']:.0f} ug/m3"),
        "Cold + smog together": (vul * W["compound"] * cold * smog,
                                 "cold air and smog on the same day"),
    }
    factors = sorted(
        ({"name": k, "contribution": round(v[0], 2), "detail": v[1]}
         for k, v in parts.items() if abs(v[0]) >= 0.05),
        key=lambda f: -f["contribution"],
    )
    total = round(max(0.0, sum(v[0] for v in parts.values())), 2)  # negative = calmer than usual

    return {
        "status": "ok", "score": total, "level": level_for(total), "factors": factors,
        "env": base_env, "vulnerability": round(vul, 2),
        "baseline": {"resting_hr": round(hr_med, 1), "hrv": round(math.exp(hrv_med), 1),
                     "bp_sys": round(sbp_med, 1), "sleep_hours": round(sleep_med, 1)},
    }


def score_timeline(readings: pd.DataFrame, weather: pd.DataFrame, profile=None) -> list:
    """Score every day of one user's timeline using only the days before each one."""
    wx = weather.copy()
    wx["prev_tmean"] = wx["tmean"].shift(1).fillna(wx["tmean"])
    df = readings.merge(wx, on="date").sort_values("date").reset_index(drop=True)
    out = []
    for i, row in df.iterrows():
        env = {k: row[k] for k in ("tmean", "tmin", "prev_tmean", "pm25")}
        res = score_day(df.iloc[:i], row, env, profile)
        res["date"] = str(pd.Timestamp(row["date"]).date())
        out.append(res)
    return out
