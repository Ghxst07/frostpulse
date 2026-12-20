
import os
import json
import boto3

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from boto3.dynamodb.conditions import Key

from auth_utils import authenticate_request


# ==================================================
# CONFIGURATION
# ==================================================

dynamodb = boto3.resource("dynamodb")

table = dynamodb.Table(
    os.getenv("SCORES_TABLE", "winter-scores")
)

IST = ZoneInfo("Asia/Kolkata")


# ==================================================
# API RESPONSE
# ==================================================

def response(status, data):

    return {
        "statusCode": status,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store"
        },
        "body": json.dumps(data, default=float)
    }


# ==================================================
# FETCH LATEST SCORE
# ==================================================

def latest_item(user_id):

    result = table.query(
        KeyConditionExpression=(
            Key("user_id").eq(user_id)
        ),
        ScanIndexForward=False,
        Limit=1
    )

    items = result.get("Items", [])

    return items[0] if items else None


# ==================================================
# GET LATEST RISK
# ==================================================

def get_latest_risk(user_id):

    item = latest_item(user_id)

    if not item:
        return response(404, {
            "error": "No risk score found"
        })

    return response(200, item)


# ==================================================
# GET HISTORICAL RISK SCORES
# ==================================================

def get_history(user_id, days, end=None):

    if end:

        end_date = datetime.fromisoformat(
            end
        ).date()

    else:

        latest = latest_item(user_id)

        end_date = (
            datetime.fromisoformat(
                latest["date"]
            ).date()
            if latest
            else datetime.now(IST).date()
        )

    start_date = (
        end_date - timedelta(days=days - 1)
    )

    params = {
        "KeyConditionExpression": (
            Key("user_id").eq(user_id)
            & Key("date").between(
                start_date.isoformat(),
                end_date.isoformat()
            )
        ),
        "ScanIndexForward": True
    }

    items = []

    while True:

        result = table.query(**params)

        items.extend(result.get("Items", []))

        if "LastEvaluatedKey" not in result:
            break

        params["ExclusiveStartKey"] = (
            result["LastEvaluatedKey"]
        )

    return response(200, {
        "user_id": user_id,
        "days": days,
        "start_date": start_date.isoformat(),
        "end_date": end_date.isoformat(),
        "count": len(items),
        "history": items
    })


# ==================================================
# MAIN LAMBDA HANDLER
# ==================================================

def lambda_handler(event, context):

    try:

        path = event.get(
            "rawPath",
            event.get("path", "")
        )

        method = (
            event.get("requestContext", {})
            .get("http", {})
            .get("method", "GET")
        )

        # Validate HTTP method

        if method != "GET":
            return response(405, {
                "error": "Method not allowed"
            })


        # Verify JWT authentication

        auth = authenticate_request(event)

        if auth is None:
            return response(401, {
                "message": (
                    "Invalid or expired session. "
                    "Please log in again."
                )
            })


        # Extract path and query parameters

        path_params = (
            event.get("pathParameters") or {}
        )

        query_params = (
            event.get("queryStringParameters") or {}
        )

        user_id = path_params.get("user_id")

        if not user_id:
            return response(400, {
                "error": "user_id is required"
            })


        # Verify ownership of requested data

        if auth["user_id"] != user_id:
            return response(403, {
                "message": (
                    "You cannot access another user's data"
                )
            })


        # GET /risk/{user_id}

        if path.startswith("/risk/"):

            return get_latest_risk(user_id)


        # GET /history/{user_id}

        if path.startswith("/history/"):

            days = int(
                query_params.get("days", 45)
            )

            if not 1 <= days <= 365:

                return response(400, {
                    "error": "days must be 1 to 365"
                })

            return get_history(
                user_id,
                days,
                query_params.get("end")
            )


        # Unknown route

        return response(404, {
            "error": "Route not found"
        })


    except ValueError:

        return response(400, {
            "error": "Invalid query parameters"
        })


    except Exception as error:

        print(
            "API error:",
            type(error).__name__
        )

        return response(500, {
            "error": "Internal server error"
        })
