"""Daily weather + PM2.5 tables with columns: date, tmean, tmin, pm25.

Two sources:
  demo_cold_snap()      -> offline, synthetic, shaped like a North-India winter
                           (a smog-only spell, then a cold snap + smog inversion).
  fetch_open_meteo()    -> REAL historical data from Open-Meteo (needs internet).

NOTE: fetch_open_meteo() was written from Open-Meteo's public API docs but could
not be run in the sandbox this code was built in (no outbound access). Test it
once on your laptop before relying on it, and check the parameter names in the
Open-Meteo docs if it errors.
"""
import json
import urllib.parse
import urllib.request

import numpy as np
import pandas as pd


def demo_cold_snap(days: int = 45, start: str = "2026-11-01", seed: int = 1) -> pd.DataFrame:
    """Synthetic scenario. Events (by day index):
         12-14  smog spike with normal temperatures   (smog-only stress)
         28-33  sharp cold snap + smog inversion       (compound stress)
    """
    rng = np.random.default_rng(seed)
    dates = pd.date_range(start, periods=days, freq="D")
    t = np.arange(days)

    tmean = 17.0 - 0.08 * t + 1.2 * np.sin(t / 6.0) + rng.normal(0, 0.9, days)
    pm25 = np.exp(rng.normal(np.log(105), 0.22, days))  # ~105 ug/m3 typical

    # smog-only event
    for d, f in zip(range(12, 15), (1.9, 2.4, 2.0)):
        if d < days:
            pm25[d] *= f

    # cold snap: sharp drop on day 28, then slow recovery; smog trapped under the cold air
    snap = {28: -8.0, 29: -8.5, 30: -7.5, 31: -6.0, 32: -4.0, 33: -2.0}
    snap_pm = {28: 2.2, 29: 2.8, 30: 2.6, 31: 2.2, 32: 1.7, 33: 1.3}
    for d, dt in snap.items():
        if d < days:
            tmean[d] += dt
            pm25[d] *= snap_pm[d]

    tmin = tmean - 7.0 + rng.normal(0, 0.8, days)
    return pd.DataFrame({
        "date": dates,
        "tmean": np.round(tmean, 1),
        "tmin": np.round(tmin, 1),
        "pm25": np.round(pm25, 0),
    })


def _get_json(url: str, params: dict) -> dict:
    full = f"{url}?{urllib.parse.urlencode(params)}"
    with urllib.request.urlopen(full, timeout=30) as resp:
        return json.loads(resp.read().decode("utf-8"))


def fetch_open_meteo(lat: float, lon: float, start: str, end: str) -> pd.DataFrame:
    """Real daily temperature (archive API) + hourly PM2.5 averaged to daily (air-quality API).
    Dates are 'YYYY-MM-DD'. Example: Lucknow lat=26.85, lon=80.95.
    """
    wx = _get_json("https://archive-api.open-meteo.com/v1/archive", {
        "latitude": lat, "longitude": lon, "start_date": start, "end_date": end,
        "daily": "temperature_2m_mean,temperature_2m_min", "timezone": "auto",
    })
    aq = _get_json("https://air-quality-api.open-meteo.com/v1/air-quality", {
        "latitude": lat, "longitude": lon, "start_date": start, "end_date": end,
        "hourly": "pm2_5", "timezone": "auto",
    })

    daily = pd.DataFrame({
        "date": pd.to_datetime(wx["daily"]["time"]),
        "tmean": wx["daily"]["temperature_2m_mean"],
        "tmin": wx["daily"]["temperature_2m_min"],
    })
    hourly = pd.DataFrame({
        "time": pd.to_datetime(aq["hourly"]["time"]),
        "pm25": aq["hourly"]["pm2_5"],
    })
    hourly["date"] = hourly["time"].dt.normalize()
    pm = hourly.groupby("date", as_index=False)["pm25"].mean()

    out = daily.merge(pm, on="date", how="inner").dropna().reset_index(drop=True)
    out["pm25"] = out["pm25"].round(0)
    return out
