"""STEP 4 - tune personas/weights against MANY seeds, not one lucky run.

    cd data-generator/winter_risk
    python tools/sweep.py                       # table across 40 seeds
    python tools/sweep.py --breakdown riya_25   # which factors drive her cold-snap days

Edit personas.py (sensitivities) or scorer.py (weights), rerun, compare.
Tuning is an assumption-setting exercise: say so in the pitch. Do not pick a seed to hide a result.
"""
import argparse
import os
import sys
from collections import defaultdict

import numpy as np

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from generator import generate_all
from personas import PERSONAS
from scorer import score_timeline
from weather import demo_cold_snap

SNAP = set(range(28, 34))     # cold snap + smog (days in demo_cold_snap)
SMOG_ONLY = set(range(12, 15))


def run(seeds, breakdown=None):
    wx = demo_cold_snap()
    agg = {p.user_id: defaultdict(list) for p in PERSONAS}
    factor_sums = defaultdict(list)

    for seed in seeds:
        readings = generate_all(PERSONAS, wx, seed=seed)
        for p in PERSONAS:
            r = readings[readings.user_id == p.user_id].drop(columns="user_id")
            res = score_timeline(r, wx, p.profile)
            ok = [(i, d) for i, d in enumerate(res) if d["status"] == "ok"]
            snap = [d["score"] for i, d in ok if i in SNAP]
            calm = [(i, d) for i, d in ok if i not in SNAP and i not in SMOG_ONLY]
            agg[p.user_id]["snap"].append(np.mean(snap))
            agg[p.user_id]["calm"].append(np.mean([d["score"] for i, d in calm]))
            agg[p.user_id]["false"].append(np.mean([d["level"] != "Normal" for i, d in calm]))
            agg[p.user_id]["snap_high"].append(np.mean([d["level"] == "High" for i, d in ok if i in SNAP]))
            if breakdown == p.user_id:
                per = defaultdict(float)
                for i, d in ok:
                    if i in SNAP:
                        for f in d["factors"]:
                            per[f["name"]] += f["contribution"]
                for name, tot in per.items():
                    factor_sums[name].append(tot / len(snap))
    return agg, factor_sums


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--seeds", type=int, default=40)
    ap.add_argument("--breakdown", help="user_id to break down by factor on cold-snap days")
    args = ap.parse_args()

    agg, factors = run(range(1, args.seeds + 1), args.breakdown)

    print(f"{'persona':<11}{'snap avg':>9}{'calm avg':>9}{'flagged on calm days':>22}{'snap days High':>16}")
    for uid, v in agg.items():
        print(f"{uid:<11}{np.mean(v['snap']):>9.2f}{np.mean(v['calm']):>9.2f}"
              f"{100 * np.mean(v['false']):>21.1f}%{100 * np.mean(v['snap_high']):>15.1f}%")

    if args.breakdown:
        print(f"\nAverage contribution per cold-snap day for {args.breakdown}:")
        for name, vals in sorted(factors.items(), key=lambda kv: -np.mean(kv[1])):
            print(f"  {name:<24}{np.mean(vals):>6.2f}")
    print("\nTargets for the story: Suresh snap avg well above Riya's; Riya's snap avg near Meera's;"
          "\nflagged-on-calm-days low (these are the bad-sleep false alarms).")


if __name__ == "__main__":
    main()
