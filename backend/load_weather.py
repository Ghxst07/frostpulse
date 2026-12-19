
import argparse
import sys
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]

GENERATOR_DIR = (
    ROOT / "data-generator" / "winter_risk"
)

sys.path.insert(0, str(GENERATOR_DIR))

from weather import demo_cold_snap


def main():

    parser = argparse.ArgumentParser()

    parser.add_argument(
        "--write",
        action="store_true",
        help="Write weather data to DynamoDB"
    )

    args = parser.parse_args()

    weather = demo_cold_snap()

    print("FROSTPULSE WEATHER DATA")
    print(f"Total records: {len(weather)}")
    print(f"Start date: {weather['date'].min()}")
    print(f"End date: {weather['date'].max()}")

    print("\nFirst five records:")
    print(weather.head().to_string(index=False))

    print("\nCold snap records:")
    print(
        weather.iloc[28:34].to_string(index=False)
    )

    if not args.write:
        print("\nDry run complete. No AWS writes.")
        return

    import boto3
    from decimal import Decimal

    dynamodb = boto3.resource(
        "dynamodb",
        region_name="ap-south-1"
    )

    table = dynamodb.Table("winter-weather")

    with table.batch_writer() as batch:

        for _, row in weather.iterrows():

            item = {
                "location": "Lucknow",
                "date": str(row["date"])[:10],
                "tmean": Decimal(str(row["tmean"])),
                "tmin": Decimal(str(row["tmin"])),
                "pm25": Decimal(str(row["pm25"])),
                "source": "synthetic_demo"
            }

            batch.put_item(Item=item)

    print(
        f"\nSuccessfully loaded "
        f"{len(weather)} weather records."
    )


if __name__ == "__main__":
    main()
