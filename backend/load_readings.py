import csv
from decimal import Decimal
import boto3

table = boto3.resource("dynamodb").Table("winter-readings")

with open("data-generator/winter_risk/out/readings.csv") as f, table.batch_writer() as batch:
    for row in csv.DictReader(f):
        batch.put_item(Item={
            "user_id": row["user_id"],
            "date": row["date"][:10],               # YYYY-MM-DD
            "resting_hr": Decimal(row["resting_hr"]),
            "hrv_rmssd": Decimal(row["hrv_rmssd"]),
            "bp_sys": Decimal(row["bp_sys"]),
            "bp_dia": Decimal(row["bp_dia"]),
            "sleep_hours": Decimal(row["sleep_hours"]),
        })
print("done")
