import os
import json
import math
import boto3
import base64
from decimal import Decimal
from datetime import datetime

dynamodb = boto3.resource("dynamodb")

table = dynamodb.Table(
    os.getenv("READINGS_TABLE", "winter-readings")
)


def response(status, body):
    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json"
        },
        "body": json.dumps(body)
    }


def validate_number(data, field, minimum, maximum):
    value = data[field]

    if isinstance(value, bool):
        raise ValueError(f"Invalid {field}")

    value = float(value)

    if not math.isfinite(value):
        raise ValueError(f"Invalid {field}")

    if not minimum <= value <= maximum:
        raise ValueError(f"{field} outside accepted range")

    return Decimal(str(value))


def lambda_handler(event, context):

    try:
        body = event.get("body", event)

        if event.get("isBase64Encoded"):
            body = base64.b64decode(body).decode()

        data = json.loads(body) if isinstance(body, str) else body

        user_id = data["user_id"]

        if not isinstance(user_id, str) or not user_id.strip():
            raise ValueError("Invalid user_id")

        timestamp = datetime.fromisoformat(
            data["timestamp"].replace("Z", "+00:00")
        )

        if "hrv_rmssd" not in data:
            data["hrv_rmssd"] = data["hrv"]

        item = {
            "user_id": user_id.strip(),
            "date": timestamp.date().isoformat(),
            "timestamp": timestamp.isoformat(),

            "resting_hr": validate_number(
                data, "resting_hr", 1, 300
            ),

            "hrv_rmssd": validate_number(
                data, "hrv_rmssd", 0, 500
            ),

            "bp_sys": validate_number(
                data, "bp_sys", 1, 350
            ),

            "bp_dia": validate_number(
                data, "bp_dia", 1, 250
            ),

            "sleep_hours": validate_number(
                data, "sleep_hours", 0, 24
            )
        }

        if item["bp_sys"] <= item["bp_dia"]:
            raise ValueError("Invalid blood pressure")

        table.put_item(Item=item)

        return response(200, {
            "message": "Reading stored successfully",
            "user_id": item["user_id"],
            "date": item["date"]
        })

    except (KeyError, ValueError, TypeError) as error:

        return response(400, {
            "error": str(error)
        })

    except Exception as error:

        print("Ingest error:", str(error))

        return response(500, {
            "error": "Internal server error"
        })