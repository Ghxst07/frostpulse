
import importlib.util
import json

from pathlib import Path
from datetime import date, timedelta

import boto3
import pytest

from moto import mock_aws


# ==================================================
# 1. PROJECT PATHS
# ==================================================

ROOT = Path(__file__).resolve().parents[2]

LAMBDAS = ROOT / "backend" / "lambdas"

DATA_FILE = (
    ROOT
    / "data-generator"
    / "winter_risk"
    / "out"
    / "post_payloads.json"
)

REFERENCE_FILE = (
    ROOT
    / "data-generator"
    / "winter_risk"
    / "out"
    / "risk_timelines.json"
)

USERS = [
    "riya_25",
    "suresh_60",
    "anil_45",
    "meera_52"
]


# ==================================================
# 2. LOAD LAMBDA MODULES
# ==================================================

def load_lambda(name, monkeypatch):

    folder = LAMBDAS / name

    monkeypatch.syspath_prepend(str(folder))

    spec = importlib.util.spec_from_file_location(
        f"integration_{name}",
        folder / "lambda_function.py"
    )

    module = importlib.util.module_from_spec(spec)

    spec.loader.exec_module(module)

    return module


# ==================================================
# 3. CREATE MOCK DYNAMODB TABLES
# ==================================================

def create_table(dynamodb, name, partition_key):

    return dynamodb.create_table(

        TableName=name,

        KeySchema=[
            {
                "AttributeName": partition_key,
                "KeyType": "HASH"
            },
            {
                "AttributeName": "date",
                "KeyType": "RANGE"
            }
        ],

        AttributeDefinitions=[
            {
                "AttributeName": partition_key,
                "AttributeType": "S"
            },
            {
                "AttributeName": "date",
                "AttributeType": "S"
            }
        ],

        BillingMode="PAY_PER_REQUEST"
    )


# ==================================================
# 4. MOCK AWS ENVIRONMENT
# ==================================================

@pytest.fixture
def pipeline(monkeypatch):

    settings = {
        "AWS_ACCESS_KEY_ID": "testing",
        "AWS_SECRET_ACCESS_KEY": "testing",
        "AWS_SESSION_TOKEN": "testing",
        "AWS_DEFAULT_REGION": "ap-south-1",
        "AWS_EC2_METADATA_DISABLED": "true",

        "READINGS_TABLE": "winter-readings",
        "WEATHER_TABLE": "winter-weather",
        "SCORES_TABLE": "winter-scores",

        "LOCATION": "Lucknow"
    }

    for key, value in settings.items():

        monkeypatch.setenv(key, value)

    # Disable real Bedrock and SNS calls.

    monkeypatch.delenv(
        "BEDROCK_MODEL_ID",
        raising=False
    )

    monkeypatch.delenv(
        "SNS_TOPIC_ARN",
        raising=False
    )

    with mock_aws():

        dynamodb = boto3.resource(
            "dynamodb",
            region_name="ap-south-1"
        )

        readings = create_table(
            dynamodb,
            "winter-readings",
            "user_id"
        )

        weather = create_table(
            dynamodb,
            "winter-weather",
            "location"
        )

        scores = create_table(
            dynamodb,
            "winter-scores",
            "user_id"
        )

        yield {

            "ingest": load_lambda(
                "ingest",
                monkeypatch
            ),

            "weather": load_lambda(
                "weather",
                monkeypatch
            ),

            "score": load_lambda(
                "score",
                monkeypatch
            ),

            "api": load_lambda(
                "api",
                monkeypatch
            ),

            "readings_table": readings,

            "weather_table": weather,

            "scores_table": scores
        }


# ==================================================
# 5. HELPER FUNCTIONS
# ==================================================

def scan_all(table):

    items = []

    params = {}

    while True:

        response = table.scan(**params)

        items.extend(
            response.get("Items", [])
        )

        if "LastEvaluatedKey" not in response:

            break

        params["ExclusiveStartKey"] = (
            response["LastEvaluatedKey"]
        )

    return items


def make_api_event(
    endpoint,
    user_id,
    params=None
):

    return {

        "rawPath": f"/{endpoint}/{user_id}",

        "pathParameters": {
            "user_id": user_id
        },

        "queryStringParameters": params or {},

        "requestContext": {
            "http": {
                "method": "GET"
            }
        }
    }


# ==================================================
# 6. COMPLETE END-TO-END INTEGRATION TEST
# ==================================================

def test_complete_pipeline(pipeline):

    print("\n")
    print("=" * 55)
    print("FROSTPULSE END-TO-END INTEGRATION TEST")
    print("=" * 55)

    # ----------------------------------------------
    # STEP A: Verify input files
    # ----------------------------------------------

    assert DATA_FILE.exists(), (
        f"Missing input dataset: {DATA_FILE}"
    )

    assert REFERENCE_FILE.exists(), (
        f"Missing reference dataset: {REFERENCE_FILE}"
    )

    records = json.loads(
        DATA_FILE.read_text(
            encoding="utf-8"
        )
    )

    assert len(records) == 180

    print("\n[PASS] Input dataset verified")

    # ----------------------------------------------
    # STEP B: Execute Ingest Lambda
    # ----------------------------------------------

    for record in records:

        event = {

            "body": json.dumps(record),

            "isBase64Encoded": False
        }

        response = pipeline[
            "ingest"
        ].lambda_handler(
            event,
            None
        )

        assert response["statusCode"] == 200, (
            f"Ingestion failed: {response}"
        )

    stored_readings = scan_all(
        pipeline["readings_table"]
    )

    assert len(stored_readings) == 180

    assert {
        item["user_id"]
        for item in stored_readings
    } == set(USERS)

    print(
        "[PASS] 180 physiological readings stored"
    )

    # ----------------------------------------------
    # STEP C: Execute Weather Lambda
    # ----------------------------------------------

    weather_event = {

        "mode": "demo",

        "start": "2026-11-01",

        "days": 45,

        "seed": 1
    }

    response = pipeline[
        "weather"
    ].lambda_handler(
        weather_event,
        None
    )

    assert response["statusCode"] == 200

    stored_weather = scan_all(
        pipeline["weather_table"]
    )

    assert len(stored_weather) == 45

    assert all(
        item["source"] == "synthetic_demo"
        for item in stored_weather
    )

    print(
        "[PASS] 45 synthetic weather records stored"
    )

    # ----------------------------------------------
    # STEP D: Execute Score Lambda
    # ----------------------------------------------

    start = date(2026, 11, 1)

    for offset in range(45):

        current_date = (
            start + timedelta(days=offset)
        ).isoformat()

        event = {

            "date": current_date,

            "notify": False
        }

        response = pipeline[
            "score"
        ].lambda_handler(
            event,
            None
        )

        assert response["statusCode"] == 200

        results = json.loads(
            response["body"]
        )

        assert len(results) == 4

        for result in results:

            assert result["date"] == current_date

            assert result["user_id"] in USERS

            if offset < 7:

                assert (
                    result["status"]
                    == "calibrating"
                )

                assert result["score"] is None

            else:

                assert (
                    result["status"] == "ok"
                )

                assert result["score"] >= 0

                assert result["level"] in {

                    "Normal",

                    "Elevated",

                    "High"
                }

            assert result["alert_sent"] is False

            assert (
                result["explanation_source"]
                == "template"
            )

    print(
        "[PASS] Daily scoring completed for all users"
    )

    # ----------------------------------------------
    # STEP E: Verify stored score records
    # ----------------------------------------------

    stored_scores = scan_all(
        pipeline["scores_table"]
    )

    assert len(stored_scores) == 180

    calibration_records = [

        item

        for item in stored_scores

        if item["status"] == "calibrating"
    ]

    calculated_records = [

        item

        for item in stored_scores

        if item["status"] == "ok"
    ]

    assert len(calibration_records) == 28

    assert len(calculated_records) == 152

    print("[PASS] 180 total score records")

    print("[PASS] 28 calibration records")

    print("[PASS] 152 calculated strain scores")

    # ----------------------------------------------
    # STEP F: Verify explanation generation
    # ----------------------------------------------

    disclaimer = (
        "This is wellness information, "
        "not medical advice."
    )

    for item in stored_scores:

        assert (
            item["explanation_source"]
            == "template"
        )

        assert isinstance(
            item["explanation"],
            str
        )

        assert item["explanation"].strip()

        assert disclaimer in item["explanation"]

    print(
        "[PASS] Template explanations verified"
    )

    # ----------------------------------------------
    # STEP G: Compare against offline reference
    # ----------------------------------------------

    reference = json.loads(
        REFERENCE_FILE.read_text(
            encoding="utf-8"
        )
    )

    reference_index = {

        (
            user_id,
            str(record["date"])[:10]
        ): record

        for user_id, timeline in reference.items()

        for record in timeline
    }

    for item in stored_scores:

        key = (
            item["user_id"],
            item["date"]
        )

        assert key in reference_index, (
            f"Missing reference record: {key}"
        )

        expected = reference_index[key]

        assert (
            item["status"] == expected["status"]
        ), f"Status mismatch: {key}"

        assert (
            item["level"] == expected["level"]
        ), f"Risk level mismatch: {key}"

        if item["status"] == "ok":

            assert float(
                item["score"]
            ) == pytest.approx(

                float(expected["score"]),

                abs=0.01,

                rel=0

            ), (

                f"Score mismatch: {key}. "

                f"Lambda={item['score']}, "

                f"Reference={expected['score']}"
            )

    print(
        "[PASS] Scores match offline reference"
    )

    # ----------------------------------------------
    # STEP H: Test History API
    # ----------------------------------------------

    for user_id in USERS:

        event = make_api_event(

            "history",

            user_id,

            {"days": "45"}
        )

        response = pipeline[
            "api"
        ].lambda_handler(
            event,
            None
        )

        assert response["statusCode"] == 200

        body = json.loads(
            response["body"]
        )

        assert body["count"] == 45

        assert len(body["history"]) == 45

        dates = [

            item["date"]

            for item in body["history"]
        ]

        assert dates == sorted(dates)

        assert dates[0] == "2026-11-01"

        assert dates[-1] == "2026-12-15"

        print(
            f"[PASS] History API: {user_id}"
        )

    # ----------------------------------------------
    # STEP I: Test Latest Risk API
    # ----------------------------------------------

    for user_id in USERS:

        event = make_api_event(

            "risk",

            user_id
        )

        response = pipeline[
            "api"
        ].lambda_handler(
            event,
            None
        )

        assert response["statusCode"] == 200

        latest = json.loads(
            response["body"]
        )

        assert latest["user_id"] == user_id

        assert latest["date"] == "2026-12-15"

        assert latest["status"] == "ok"

        assert float(latest["score"]) >= 0

        assert latest["level"] in {

            "Normal",

            "Elevated",

            "High"
        }

        print(

            f"[PASS] Latest risk API: {user_id} | "

            f"Score: {latest['score']} | "

            f"Level: {latest['level']}"
        )

    # ----------------------------------------------
    # STEP J: Final summary
    # ----------------------------------------------

    print("\n" + "=" * 55)

    print("FROSTPULSE PIPELINE TEST PASSED")

    print("=" * 55)

    print("Users processed: 4")

    print("Simulation days: 45")

    print("Physiological readings: 180")

    print("Weather records: 45")

    print("Calibration records: 28")

    print("Calculated scores: 152")

    print("Total score records: 180")

    print("All four Lambda handlers verified")

    print("No real AWS writes or notifications")

    print("=" * 55)
