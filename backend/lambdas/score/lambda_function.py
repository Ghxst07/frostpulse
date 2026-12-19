
import os
import json
import math
import boto3
import pandas as pd

from decimal import Decimal
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from boto3.dynamodb.conditions import Key
from botocore.exceptions import ClientError

from scorer import score_day, WINDOW
from personas import PERSONAS

from prompts import (
    SYSTEM_PROMPT,
    build_bedrock_prompt,
    template_explanation
)

dynamodb = boto3.resource("dynamodb")

bedrock = boto3.client("bedrock-runtime")
sns = boto3.client("sns")

readings_table = dynamodb.Table(
    os.getenv("READINGS_TABLE", "winter-readings")
)

weather_table = dynamodb.Table(
    os.getenv("WEATHER_TABLE", "winter-weather")
)

scores_table = dynamodb.Table(
    os.getenv("SCORES_TABLE", "winter-scores")
)

LOCATION = os.getenv("LOCATION", "Lucknow")

MODEL_ID = os.getenv("BEDROCK_MODEL_ID")
SNS_TOPIC_ARN = os.getenv("SNS_TOPIC_ARN")

IST = ZoneInfo("Asia/Kolkata")

FEATURES = [
    "resting_hr",
    "hrv_rmssd",
    "bp_sys",
    "sleep_hours"
]

DISCLAIMER = (
    "This is wellness information, not medical advice."
)


# -----------------------------------------
# 1. Fetch physiological readings
# -----------------------------------------


DEFAULT_PROFILES = {
    persona.user_id: {
        **persona.profile,
        "first_name": persona.name.split(",")[0]
    }
    for persona in PERSONAS
}

def get_readings(user_id, date):

    target = datetime.fromisoformat(date).date()

    start = (
        target - timedelta(days=WINDOW)
    ).isoformat()

    params = {
        "KeyConditionExpression": (
            Key("user_id").eq(user_id)
            & Key("date").between(start, date)
        ),
        "ScanIndexForward": True
    }

    items = []

    while True:

        result = readings_table.query(**params)

        items.extend(result.get("Items", []))

        if "LastEvaluatedKey" not in result:
            break

        params["ExclusiveStartKey"] = (
            result["LastEvaluatedKey"]
        )

    return items


# -----------------------------------------
# 2. Fetch environmental conditions
# -----------------------------------------

def get_environment(date):

    previous_date = (
        datetime.fromisoformat(date).date()
        - timedelta(days=1)
    ).isoformat()

    today = weather_table.get_item(
        Key={
            "location": LOCATION,
            "date": date
        }
    ).get("Item")

    previous = weather_table.get_item(
        Key={
            "location": LOCATION,
            "date": previous_date
        }
    ).get("Item")

    if not today:
        return None

    if previous and (
        previous.get("source") != today.get("source")
    ):
        raise ValueError(
            "Weather sources do not match"
        )

    env = {
        "tmean": float(today["tmean"]),
        "tmin": float(today["tmin"]),
        "pm25": float(today["pm25"]),
        "prev_tmean": (
            float(previous["tmean"])
            if previous
            else float(today["tmean"])
        )
    }

    if not all(
        math.isfinite(v) for v in env.values()
    ):
        raise ValueError("Invalid environmental data")

    return env


# -----------------------------------------
# 3. Discover users
# -----------------------------------------

def get_users():

    users = set()

    params = {
        "ProjectionExpression": "user_id"
    }

    while True:

        result = readings_table.scan(**params)

        for item in result.get("Items", []):
            users.add(item["user_id"])

        if "LastEvaluatedKey" not in result:
            break

        params["ExclusiveStartKey"] = (
            result["LastEvaluatedKey"]
        )

    return sorted(users)


# -----------------------------------------
# 4. Convert DynamoDB data
# -----------------------------------------

def prepare_reading(item):

    reading = {
        feature: float(item[feature])
        for feature in FEATURES
    }

    if not all(
        math.isfinite(v)
        for v in reading.values()
    ):
        raise ValueError("Non-finite health reading")

    if reading["hrv_rmssd"] <= 0:
        raise ValueError("HRV must be positive")

    return reading


# -----------------------------------------
# 5. Calculate actual FrostPulse score
# -----------------------------------------

def calculate_risk(readings, env, date, profile=None):

    history = []
    today = None

    for item in readings:

        prepared = prepare_reading(item)

        if item["date"] < date:
            history.append(prepared)

        elif item["date"] == date:
            today = prepared

    if today is None:
        return None

    history_df = pd.DataFrame(
        history,
        columns=FEATURES
    )

    result = score_day(
        history=history_df,
        today=today,
        env=env,
        profile=profile
    )

    return result


# -----------------------------------------
# 6. Bedrock explanation with fallback
# -----------------------------------------

def generate_explanation(result, first_name):

    fallback = template_explanation(
        result,
        first_name
    )

    if DISCLAIMER not in fallback:
        fallback += " " + DISCLAIMER

    if result["status"] != "ok":
        return fallback, "template"

    if not MODEL_ID:
        return fallback, "template"

    prompt = build_bedrock_prompt(
        result,
        first_name
    )

    try:

        response = bedrock.converse(
            modelId=MODEL_ID,

            system=[
                {"text": SYSTEM_PROMPT}
            ],

            messages=[
                {
                    "role": "user",
                    "content": [
                        {"text": prompt}
                    ]
                }
            ],

            inferenceConfig={
                "maxTokens": 200,
                "temperature": 0.2
            }
        )

        blocks = response[
            "output"
        ]["message"]["content"]

        explanation = " ".join(
            block["text"]
            for block in blocks
            if "text" in block
        ).strip()

        if not explanation.endswith(DISCLAIMER):
            return fallback, "template"

        return explanation, "bedrock"

    except Exception as error:

        print(
            "Bedrock fallback:",
            type(error).__name__
        )

        return fallback, "template"


# -----------------------------------------
# 7. DynamoDB numeric conversion
# -----------------------------------------

def to_dynamodb(value):

    return json.loads(
        json.dumps(
            value,
            default=float,
            allow_nan=False
        ),
        parse_float=Decimal
    )



# -----------------------------------------
# 8. High-level SNS alert
# -----------------------------------------

def send_alert(user_id, date, result):

    if not SNS_TOPIC_ARN:
        print("alert skipped: SNS_TOPIC_ARN not set")
        return False

    if result["status"] != "ok":
        return False

    if result["level"] != "High":
        return False

    key = {
        "user_id": user_id,
        "date": date
    }

    # Claim alert before publishing to reduce duplicates.
    try:

        scores_table.update_item(
            Key=key,
            UpdateExpression=(
                "SET alert_state = :pending"
            ),
            ConditionExpression=(
                "attribute_not_exists(alert_state)"
            ),
            ExpressionAttributeValues={
                ":pending": "pending"
            }
        )

    except ClientError as error:

        if error.response["Error"]["Code"] == (
            "ConditionalCheckFailedException"
        ):
            print("alert skipped: already claimed for", user_id, date)
            return False

        raise

    try:

        sns.publish(
            TopicArn=SNS_TOPIC_ARN,
            Subject="FrostPulse Awareness Alert",
            Message=(
                "An elevated winter wellness "
                f"awareness signal was recorded on {date}. "
                "Check the FrostPulse demo dashboard. "
                + DISCLAIMER
            )
        )

    except Exception:

        scores_table.update_item(
            Key=key,
            UpdateExpression="REMOVE alert_state",
            ConditionExpression="alert_state = :pending",
            ExpressionAttributeValues={
                ":pending": "pending"
            }
        )

        raise

    scores_table.update_item(
        Key=key,
        UpdateExpression="SET alert_state = :sent",
        ExpressionAttributeValues={
            ":sent": "sent"
        }
    )

    return True


# -----------------------------------------
# 9. Process a single user
# -----------------------------------------

def process_user(
    user_id,
    date,
    profile=None,
    first_name="there",
    notify=False
):

    readings = get_readings(user_id, date)

    env = get_environment(date)

    if not readings or env is None:

        return {
            "user_id": user_id,
            "date": date,
            "status": "missing_data"
        }

    result = calculate_risk(
        readings,
        env,
        date,
        profile
    )

    if result is None:

        return {
            "user_id": user_id,
            "date": date,
            "status": "missing_current_reading"
        }

    explanation, source = generate_explanation(
        result,
        first_name
    )

    item = {
        **result,
        "explanation": explanation,
        "explanation_source": source,
        "updated_at": datetime.now(IST).isoformat()
    }

    # Update rather than replace, preserving alert state.
    item = to_dynamodb(item)

    names = {}
    values = {}
    assignments = []

    for i, (key, value) in enumerate(item.items()):

        names[f"#k{i}"] = key
        values[f":v{i}"] = value

        assignments.append(
            f"#k{i} = :v{i}"
        )

    scores_table.update_item(
        Key={
            "user_id": user_id,
            "date": date
        },
        UpdateExpression=(
            "SET " + ", ".join(assignments)
        ),
        ExpressionAttributeNames=names,
        ExpressionAttributeValues=values
    )

    alert_sent = False

    if notify:
        alert_sent = send_alert(
            user_id,
            date,
            result
        )

    return {
        "user_id": user_id,
        "date": date,
        "status": result["status"],
        "score": result["score"],
        "level": result["level"],
        "alert_sent": alert_sent,
        "explanation_source": source
    }


# -----------------------------------------
# 10. Lambda entry point
# -----------------------------------------

def lambda_handler(event, context):

    date = event.get(
        "date",
        datetime.now(IST).date().isoformat()
    )

    date = datetime.fromisoformat(
        date
    ).date().isoformat()

    users = (
        [event["user_id"]]
        if event.get("user_id")
        else get_users()
    )

    profiles = event.get("profiles", {})

    notify = event.get("notify", False) is True

    results = []
    errors = []

    for user_id in users:

        try:

            profile = {**DEFAULT_PROFILES.get(user_id, {}), **profiles.get(user_id, {})}

            results.append(
                process_user(
                    user_id=user_id,
                    date=date,
                    profile=profile,
                    first_name=profile.get(
                        "first_name",
                        "there"
                    ),
                    notify=notify
                )
            )

        except Exception as error:

            print(
                "Scoring error:",
                type(error).__name__
            )

            errors.append(user_id)

    if errors:
        raise RuntimeError(
            f"Scoring failed for {len(errors)} user(s)"
        )

    return {
        "statusCode": 200,
        "body": json.dumps(results, default=float)
    }

