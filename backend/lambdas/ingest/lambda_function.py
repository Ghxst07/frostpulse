
import os
import json
import math
import boto3

from decimal import Decimal
from datetime import datetime

from auth_utils import (
    authenticate_request,
    valid_user_id,
    parse_body
)


# ==================================================
# CONFIGURATION
# ==================================================

dynamodb = boto3.resource("dynamodb")

table = dynamodb.Table(
    os.getenv("READINGS_TABLE", "winter-readings")
)


# ==================================================
# API RESPONSE
# ==================================================

def response(status, body):

    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store"
        },
        "body": json.dumps(body)
    }


# ==================================================
# VALIDATE NUMERIC READINGS
# ==================================================

def validate_number(data, field, minimum, maximum):

    value = data[field]

    if isinstance(value, bool):
        raise ValueError(f"Invalid {field}")

    value = float(value)

    if not math.isfinite(value):
        raise ValueError(f"Invalid {field}")

    if not minimum <= value <= maximum:
        raise ValueError(
            f"{field} outside accepted range"
        )

    return Decimal(str(value))


# ==================================================
# MAIN LAMBDA HANDLER
# ==================================================

def lambda_handler(event, context):

    try:

        # Verify JWT authentication

        auth = authenticate_request(event)

        if auth is None:
            return response(401, {
                "message": (
                    "Invalid or expired session. "
                    "Please log in again."
                )
            })


        # Parse incoming wearable readings

        data = parse_body(event)

        user_id = data.get("user_id")


        # Validate user ID

        if not valid_user_id(user_id):
            raise ValueError("Invalid user_id")


        # Verify ownership of submitted readings

        if auth["user_id"] != user_id:
            return response(403, {
                "message": (
                    "You cannot submit readings "
                    "for another user"
                )
            })


        # Parse timestamp

        timestamp = datetime.fromisoformat(
            data["timestamp"].replace("Z", "+00:00")
        )


        # Support both HRV field names

        if "hrv_rmssd" not in data:
            data["hrv_rmssd"] = data["hrv"]


        # Validate and prepare DynamoDB item

        item = {
            "user_id": user_id,

            "date": timestamp.date().isoformat(),

            "timestamp": timestamp.isoformat(),

            "resting_hr": validate_number(
                data,
                "resting_hr",
                1,
                300
            ),

            "hrv_rmssd": validate_number(
                data,
                "hrv_rmssd",
                0.01,
                500
            ),

            "bp_sys": validate_number(
                data,
                "bp_sys",
                1,
                350
            ),

            "bp_dia": validate_number(
                data,
                "bp_dia",
                1,
                250
            ),

            "sleep_hours": validate_number(
                data,
                "sleep_hours",
                0,
                24
            )
        }


        # Validate blood pressure relationship

        if item["bp_sys"] <= item["bp_dia"]:
            raise ValueError(
                "Invalid blood pressure"
            )


        # Store readings in DynamoDB

        table.put_item(Item=item)


        # Successful response

        return response(200, {
            "message": "Reading stored successfully",
            "user_id": item["user_id"],
            "date": item["date"]
        })


    # Handle invalid input

    except (
        KeyError,
        ValueError,
        TypeError,
        AttributeError
    ) as error:

        return response(400, {
            "error": str(error)
        })


    # Handle unexpected server errors

    except Exception as error:

        print(
            "Ingest error:",
            type(error).__name__
        )

        return response(500, {
            "error": "Internal server error"
        })
