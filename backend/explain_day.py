"""STEP 3 - see exactly why one day got its score (used to investigate Riya's 11-30 High).

    python backend/explain_day.py riya_25 2026-11-30
    python backend/explain_day.py riya_25 2026-11-30 --around 3
"""
import argparse
import sys
from datetime import date, timedelta

from export_scores import REGION, to_native


def format_day(item):
    it = to_native(item)
    lines = [f"{it['date']}  score={it.get('score')}  level={it.get('level')}  "
             f"vulnerability={it.get('vulnerability')}"]
    env = it.get("env", {})
    lines.append(f"  weather: mean {env.get('tmean')} C, low {env.get('tmin')} C, "
                 f"drop {env.get('temp_drop')} C, PM2.5 {env.get('pm25')}")
    base = it.get("baseline", {})
    lines.append(f"  usual:   HR {base.get('resting_hr')}, HRV {base.get('hrv')}, "
                 f"SBP {base.get('bp_sys')}, sleep {base.get('sleep_hours')}")
    body = env_total = 0.0
    for f in it.get("factors", []):
        is_env = f["name"] in ("Cold", "Smog (PM2.5)", "Cold + smog together")
        env_total += f["contribution"] if is_env else 0
        body += 0 if is_env else f["contribution"]
        tag = "weather" if is_env else "body   "
        lines.append(f"    [{tag}] {f['contribution']:>6.2f}  {f['name']:<22} {f['detail']}")
    lines.append(f"  body signals total {body:.2f}  |  weather terms total {env_total:.2f}")
    lines.append(f"  alert_sent={it.get('alert_sent')}")
    if it.get("explanation"):
        lines.append(f"  text: {it['explanation']}")
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("user_id")
    ap.add_argument("date", help="YYYY-MM-DD")
    ap.add_argument("--around", type=int, default=0, help="also list N days either side")
    ap.add_argument("--table", default="winter-scores")
    args = ap.parse_args()

    import boto3
    table = boto3.resource("dynamodb", region_name=REGION).Table(args.table)

    resp = table.get_item(Key={"user_id": args.user_id, "date": args.date})
    if "Item" not in resp:
        print("No such item. Check user_id, date and region.")
        return 1
    print(format_day(resp["Item"]))

    if args.around:
        d0 = date.fromisoformat(args.date)
        print("\nNeighbouring days:")
        for k in range(-args.around, args.around + 1):
            d = (d0 + timedelta(days=k)).isoformat()
            r = table.get_item(Key={"user_id": args.user_id, "date": d}).get("Item")
            if r:
                r = to_native(r)
                print(f"  {d}  score={r.get('score')}  {r.get('level')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
