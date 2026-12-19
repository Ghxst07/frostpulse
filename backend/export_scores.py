"""STEP 2 - export live scores so the dashboard's mock data matches the real API.

    python backend/export_scores.py
    python backend/export_scores.py --out docs/sample/risk_timelines.json

Output shape (same as the old run_demo.py file, so Chetnenab's code keeps working):
    { "suresh_60": [ {date, status, score, level, factors, env, ...}, ... ], ... }
"""
import argparse
import json
import sys
from decimal import Decimal
from pathlib import Path

REGION = "ap-south-1"


def to_native(obj):
    """DynamoDB returns Decimal; JSON needs int/float."""
    if isinstance(obj, Decimal):
        return int(obj) if obj == obj.to_integral_value() else float(obj)
    if isinstance(obj, dict):
        return {k: to_native(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [to_native(v) for v in obj]
    return obj


def scan_all(table):
    items, kwargs = [], {}
    while True:
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        if "LastEvaluatedKey" not in resp:
            return items
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


def group_timelines(raw_items):
    """user_id -> list of days, oldest first. Calibrating days get score=None (contract)."""
    out = {}
    for raw in raw_items:
        item = to_native(raw)
        uid = item.pop("user_id")
        if item.get("status") == "calibrating":
            item.setdefault("score", None)
            item.setdefault("level", "Calibrating")
            item.setdefault("factors", [])
        out.setdefault(uid, []).append(item)
    for days in out.values():
        days.sort(key=lambda d: d["date"])
    return dict(sorted(out.items()))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--table", default="winter-scores")
    ap.add_argument("--out", default="docs/sample/risk_timelines.json")
    args = ap.parse_args()

    import boto3
    table = boto3.resource("dynamodb", region_name=REGION).Table(args.table)
    timelines = group_timelines(scan_all(table))

    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(timelines, indent=1))

    print(f"Wrote {out}")
    for uid, days in timelines.items():
        scored = [d for d in days if d.get("score") is not None]
        high = sum(d["level"] == "High" for d in scored)
        top = max((d["score"] for d in scored), default=None)
        print(f"  {uid:<12} {len(days)} days, {len(scored)} scored, High on {high}, max {top}")
    print("\nCopy it to frontend/src/mock/ too, commit, and tell Chetnenab.")


if __name__ == "__main__":
    sys.exit(main())
