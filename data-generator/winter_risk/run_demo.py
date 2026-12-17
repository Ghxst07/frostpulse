"""Run the full pipeline locally.

    python run_demo.py                         # offline synthetic cold-snap scenario
    python run_demo.py --real --lat 26.85 --lon 80.95 --start 2025-12-01 --end 2026-01-15
"""
import argparse
import json
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from generator import generate_all, to_post_payloads
from personas import PERSONAS
from prompts import template_explanation
from scorer import BANDS, score_timeline
from weather import demo_cold_snap, fetch_open_meteo

COLD_SNAP_DAYS = range(28, 34)   # only meaningful for the built-in demo scenario


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--real", action="store_true", help="fetch real weather/AQI from Open-Meteo")
    ap.add_argument("--lat", type=float, default=26.85)
    ap.add_argument("--lon", type=float, default=80.95)
    ap.add_argument("--start", default="2025-12-01")
    ap.add_argument("--end", default="2026-01-15")
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="out")
    args = ap.parse_args()
    os.makedirs(args.out, exist_ok=True)

    weather = (fetch_open_meteo(args.lat, args.lon, args.start, args.end)
               if args.real else demo_cold_snap())
    readings = generate_all(PERSONAS, weather, seed=args.seed)
    readings.to_csv(f"{args.out}/readings.csv", index=False)
    with open(f"{args.out}/post_payloads.json", "w") as f:
        json.dump(to_post_payloads(readings), f, indent=1)

    all_results, rows = {}, []
    for p in PERSONAS:
        r = readings[readings.user_id == p.user_id].drop(columns="user_id")
        res = score_timeline(r, weather, p.profile)
        first = p.name.split(",")[0]
        for d in res:
            d["explanation"] = template_explanation(d, first)
        all_results[p.user_id] = res
        for d in res:
            rows.append({"user_id": p.user_id, "date": d["date"], "score": d["score"], "level": d["level"]})

    with open(f"{args.out}/risk_timelines.json", "w") as f:
        json.dump(all_results, f, indent=1, default=str)
    pd.DataFrame(rows).to_csv(f"{args.out}/scores.csv", index=False)

    summarize(all_results, weather, args.real)
    plot(all_results, weather, f"{args.out}/timeline.png")
    print(f"\nWrote files to ./{args.out}/")


def summarize(all_results, weather, real):
    print(f"{'persona':<12}{'max':>6}{'High':>6}{'Elev':>6}{'Normal':>8}"
          + ("" if real else f"{'snap avg':>10}{'other avg':>11}"))
    for uid, res in all_results.items():
        scored = [d for d in res if d["status"] == "ok"]
<<<<<<< HEAD
=======
        if not scored:
            print(f"{uid:<12} no scored days")
            continue
>>>>>>> 6e568bdab00c2f69a81f1dd1f80c84ca4f955f5d
        lv = [d["level"] for d in scored]
        line = (f"{uid:<12}{max(d['score'] for d in scored):>6.1f}{lv.count('High'):>6}"
                f"{lv.count('Elevated'):>6}{lv.count('Normal'):>8}")
        if not real:
            snap = [d["score"] for i, d in enumerate(res) if i in COLD_SNAP_DAYS and d["status"] == "ok"]
            rest = [d["score"] for i, d in enumerate(res) if i not in COLD_SNAP_DAYS and d["status"] == "ok"]
            line += f"{sum(snap)/len(snap):>10.2f}{sum(rest)/len(rest):>11.2f}"
        print(line)


def plot(all_results, weather, path):
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(11, 7), sharex=True,
                                 gridspec_kw={"height_ratios": [1, 1.6]})
    a1.plot(weather["date"], weather["tmean"], color="tab:blue", label="Mean temp (C)")
    a1.set_ylabel("Temp (C)", color="tab:blue")
    b = a1.twinx()
    b.plot(weather["date"], weather["pm25"], color="tab:red", label="PM2.5")
    b.set_ylabel("PM2.5 (ug/m3)", color="tab:red")
    a1.set_title("Weather and air quality (simulated demo scenario unless --real)")

    for uid, res in all_results.items():
        pts = [(d["date"], d["score"]) for d in res if d["status"] == "ok"]
        a2.plot(pd.to_datetime([x[0] for x in pts]), [x[1] for x in pts], label=uid, marker="o", ms=3)
    a2.axhline(BANDS[0], ls="--", color="orange", lw=1)
    a2.axhline(BANDS[1], ls="--", color="red", lw=1)
    a2.set_ylabel("Winter strain score")
    a2.legend(loc="upper left", fontsize=8)
    a2.set_title("Same weather, different people")
    fig.tight_layout()
    fig.savefig(path, dpi=130)


if __name__ == "__main__":
    main()
