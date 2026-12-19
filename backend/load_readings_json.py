
import argparse
import importlib.util
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

DATA_FILE = (
    ROOT
    / "data-generator"
    / "winter_risk"
    / "out"
    / "post_payloads.json"
)

INGEST_FILE = (
    ROOT
    / "backend"
    / "lambdas"
    / "ingest"
    / "lambda_function.py"
)


def load_ingest_handler():
    spec = importlib.util.spec_from_file_location(
        "winter_ingest",
        INGEST_FILE
    )

    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)

    return module.lambda_handler


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--write",
        action="store_true",
        help="Write readings to AWS DynamoDB"
    )

    args = parser.parse_args()

    with DATA_FILE.open(
        "r", encoding="utf-8"
    ) as file:
        records = json.load(file)

    if not isinstance(records, list):
        raise ValueError("Expected a JSON list")

    required = {
        "user_id",
        "timestamp",
        "resting_hr",
        "hrv",
        "bp_sys",
        "bp_dia",
        "sleep_hours"
    }

    seen = set()

    for index, record in enumerate(records):

        missing = required - record.keys()

        if missing:
            raise ValueError(
                f"Record {index}: missing {missing}"
            )

        key = (
            record["user_id"],
            record["timestamp"][:10]
        )

        if key in seen:
            raise ValueError(
                f"Duplicate daily reading: {key}"
            )

        seen.add(key)

    users = sorted({
        record["user_id"]
        for record in records
    })

    print("FROSTPULSE READINGS LOADER")
    print(f"Records found: {len(records)}")
    print(f"Users found: {len(users)}")
    print(f"Users: {users}")

    if not args.write:
        print("Dry run complete. No AWS writes.")
        return

    handler = load_ingest_handler()

    success = 0
    failed = 0

    for record in records:

        event = {
            "body": json.dumps(record),
            "isBase64Encoded": False
        }

        response = handler(event, None)

        if 200 <= response["statusCode"] < 300:
            success += 1

            print(
                f"[OK] {record['user_id']} "
                f"{record['timestamp']}"
            )

        else:
            failed += 1

            print(
                f"[FAILED] {record['user_id']} "
                f"{response.get('body')}"
            )

    print("\nLOADING COMPLETE")
    print(f"Successful: {success}")
    print(f"Failed: {failed}")

    if failed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
