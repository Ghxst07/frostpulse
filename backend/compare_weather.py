"""OPTIONAL sanity check - are the weather rows in DynamoDB the same as demo_cold_snap()?

The readings were generated against demo_cold_snap() weather. If the weather rows in
DynamoDB differ (e.g. the weather Lambda's demo mode made its own series), the scorer
sees a different cold snap than the one baked into the readings.
(The 12.11 vs 10.89 mismatch was NOT this; it was missing user profiles. See STEP 1.)

    python backend/compare_weather.py            # report only
    python backend/compare_weather.py --fix      # overwrite DynamoDB rows with demo_cold_snap()
"""
import argparse
import sys
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "data-generator" / "winter_risk"))

REGION = "ap-south-1"
FIELDS = ("tmean", "tmin", "pm25")


def to_float(v):
    return float(v) if isinstance(v, Decimal) else v


def scan_location(table, location):
    from boto3.dynamodb.conditions import Key   # imported here so tests need no boto3
    items, kwargs = [], {"KeyConditionExpression": Key("location").eq(location)}
    while True:
        resp = table.query(**kwargs)
        items.extend(resp.get("Items", []))
        if "LastEvaluatedKey" not in resp:
            return items
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


def compare(db_items, expected_df, tol=0.05):
    """Return (list of mismatch strings, number of days compared)."""
    db = {it["date"]: it for it in db_items}
    problems = []
    for row in expected_df.itertuples(index=False):
        d = str(row.date.date())
        if d not in db:
            problems.append(f"{d}: missing in DynamoDB")
            continue
        for f in FIELDS:
            a, b = to_float(db[d][f]), float(getattr(row, f))
            if abs(a - b) > tol:
                problems.append(f"{d}: {f} DynamoDB={a} expected={b}")
    extra = sorted(set(db) - {str(x.date()) for x in expected_df["date"]})
    if extra:
        problems.append(f"extra dates in DynamoDB: {extra[:5]}{'...' if len(extra) > 5 else ''}")
    return problems, len(expected_df)


def main():
    from weather import demo_cold_snap

    ap = argparse.ArgumentParser()
    ap.add_argument("--table", default="winter-weather")
    ap.add_argument("--location", default="lucknow")
    ap.add_argument("--fix", action="store_true", help="overwrite rows with demo_cold_snap()")
    args = ap.parse_args()

    import boto3
    table = boto3.resource("dynamodb", region_name=REGION).Table(args.table)

    expected = demo_cold_snap()          # same defaults run_demo.py used to generate readings
    problems, n = compare(scan_location(table, args.location), expected)

    if not problems:
        print(f"OK: all {n} weather rows match demo_cold_snap().")
        return 0

    print(f"{len(problems)} problem(s) found:")
    for p in problems[:15]:
        print("  ", p)
    if len(problems) > 15:
        print(f"   ... and {len(problems) - 15} more")

    if not args.fix:
        print("\nThe live weather differs from the weather the readings were generated for.")
        print("Re-run with --fix to overwrite, then re-score and re-export.")
        return 1

    if input(f"Overwrite {n} rows in {args.table} for '{args.location}'? [y/N] ").lower() != "y":
        print("Cancelled.")
        return 1
    with table.batch_writer() as batch:
        for row in expected.itertuples(index=False):
            batch.put_item(Item={
                "location": args.location, "date": str(row.date.date()),
                "tmean": Decimal(str(row.tmean)), "tmin": Decimal(str(row.tmin)),
                "pm25": Decimal(str(row.pm25)),
            })
    print("Done. Now re-run your scoring script and export_scores.py.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
