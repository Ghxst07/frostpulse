
import importlib.util
import json
import sys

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

SHARED = ROOT / "backend" / "shared"

sys.path.insert(0, str(SHARED))

import auth_utils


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
        "USERS_TABLE": "winter-users",

        "LOCATION": "lucknow"
    }

    for key, value in settings.items():
        monkeypatch.setenv(key, value)

    monkeypatch.delenv(
        "BEDROCK_MODEL_ID",
        raising=False
    )

    monkeypatch.delenv(
        "SNS_TOPIC_ARN",
        raising=False
    )

    auth_utils.get_jwt_secret.cache_clear()

    try:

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

            users = dynamodb.create_table(
                TableName="winter-users",

                KeySchema=[
                    {
                        "AttributeName": "user_id",
                        "KeyType": "HASH"
                    }
                ],

                AttributeDefinitions=[
                    {
                        "AttributeName": "user_id",
                        "AttributeType": "S"
                    }
                ],

                BillingMode="PAY_PER_REQUEST"
            )

            # Create mock JWT signing secret

            secrets = boto3.client(
                "secretsmanager",
                region_name="ap-south-1"
            )

            secrets.create_secret(
                Name=auth_utils.JWT_SECRET_ID,
                SecretString=(
                    "mock-integration-secret-" * 5
                )
            )

            # Provision reserved demo users
            # Only inside mocked AWS

            demo_password = "DemoTestPassword123!"

            password_hash = auth_utils.hash_password(
                demo_password
            )

            for user_id in USERS:

                name, age = user_id.rsplit("_", 1)

                users.put_item(
                    Item={
                        "user_id": user_id,
                        "name": name.capitalize(),
                        "age": int(age),
                        "password_hash": password_hash,
                        "created_at": (
                            "2026-11-01T00:00:00+00:00"
                        )
                    }
                )

            signup = load_lambda(
                "signup", monkeypatch
            )

            login = load_lambda(
                "login", monkeypatch
            )

            # Login each demo user and obtain JWT

            tokens = {}

            for user_id in USERS:

                response = login.lambda_handler(
                    {
                        "body": json.dumps({
                            "user_id": user_id,
                            "password": demo_password
                        })
                    },
                    None
                )

                assert response["statusCode"] == 200

                body = json.loads(response["body"])

                assert body["user_id"] == user_id

                tokens[user_id] = body["token"]

            yield {
                "signup": signup,
                "login": login,

                "ingest": load_lambda(
                    "ingest", monkeypatch
                ),

                "weather": load_lambda(
                    "weather", monkeypatch
                ),

                "score": load_lambda(
                    "score", monkeypatch
                ),

                "api": load_lambda(
                    "api", monkeypatch
                ),

                "readings_table": readings,
                "weather_table": weather,
                "scores_table": scores,
                "users_table": users,

                "tokens": tokens
            }

    finally:

        auth_utils.get_jwt_secret.cache_clear()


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
    token=None,
    params=None
):

    headers = {}

    if token:
        headers["Authorization"] = f"Bearer {token}"

    return {
        "rawPath": f"/{endpoint}/{user_id}",

        "pathParameters": {
            "user_id": user_id
        },

        "queryStringParameters": params or {},

        "headers": headers,

        "requestContext": {
            "http": {
                "method": "GET"
            }
        }
    }


def make_ingest_event(record, token=None):

    headers = {
        "Content-Type": "application/json"
    }

    if token:
        headers["Authorization"] = f"Bearer {token}"

    return {
        "body": json.dumps(record),
        "isBase64Encoded": False,
        "headers": headers
    }


# ==================================================
# 6. COMPLETE AUTHENTICATED PIPELINE
# ==================================================

def test_complete_pipeline(pipeline):

    print("\n" + "=" * 55)
    print("FROSTPULSE AUTHENTICATED INTEGRATION TEST")
    print("=" * 55)

    tokens = pipeline["tokens"]

    # STEP A: Verify input datasets

    assert DATA_FILE.exists(), (
        f"Missing input dataset: {DATA_FILE}"
    )

    assert REFERENCE_FILE.exists(), (
        f"Missing reference dataset: {REFERENCE_FILE}"
    )

    records = json.loads(
        DATA_FILE.read_text(encoding="utf-8")
    )

    assert len(records) == 180

    print("[PASS] Input dataset verified")

    assert len(tokens) == 4

    print("[PASS] All four demo users logged in")

    # STEP B: Authenticated ingestion

    for record in records:

        user_id = record["user_id"]

        event = make_ingest_event(
            record,
            tokens[user_id]
        )

        response = pipeline[
            "ingest"
        ].lambda_handler(event, None)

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
        "[PASS] 180 authenticated readings stored"
    )

    # STEP C: Weather Lambda

    weather_event = {
        "mode": "demo",
        "start": "2026-11-01",
        "days": 45,
        "seed": 1
    }

    response = pipeline[
        "weather"
    ].lambda_handler(weather_event, None)

    assert response["statusCode"] == 200

    stored_weather = scan_all(
        pipeline["weather_table"]
    )

    assert len(stored_weather) == 45

    assert all(
        item["source"] == "synthetic_demo"
        for item in stored_weather
    )

    print("[PASS] 45 synthetic weather records stored")

    # STEP D: Score Lambda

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
        ].lambda_handler(event, None)

        assert response["statusCode"] == 200

        results = json.loads(response["body"])

        assert len(results) == 4

        for result in results:

            assert result["date"] == current_date
            assert result["user_id"] in USERS

            if offset < 7:

                assert result["status"] == "calibrating"
                assert result["score"] is None

            else:

                assert result["status"] == "ok"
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

    # STEP E: Verify score records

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

    # STEP F: Verify explanations

    disclaimer = (
        "This is wellness information, "
        "not medical advice."
    )

    for item in stored_scores:

        assert (
            item["explanation_source"] == "template"
        )

        assert isinstance(item["explanation"], str)

        assert item["explanation"].strip()

        assert disclaimer in item["explanation"]

    print("[PASS] Template explanations verified")

    # STEP G: Compare against offline reference

    reference = json.loads(
        REFERENCE_FILE.read_text(encoding="utf-8")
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

    print("[PASS] Scores match offline reference")

    # STEP H: Authenticated History API

    for user_id in USERS:

        event = make_api_event(
            "history",
            user_id,
            token=tokens[user_id],
            params={"days": "45"}
        )

        response = pipeline[
            "api"
        ].lambda_handler(event, None)

        assert response["statusCode"] == 200

        body = json.loads(response["body"])

        assert body["count"] == 45
        assert len(body["history"]) == 45

        assert all(
            item["user_id"] == user_id
            for item in body["history"]
        )

        dates = [
            item["date"]
            for item in body["history"]
        ]

        assert dates == sorted(dates)
        assert dates[0] == "2026-11-01"
        assert dates[-1] == "2026-12-15"

        print(
            f"[PASS] Authenticated History: {user_id}"
        )

    # STEP I: Authenticated Latest Risk API

    for user_id in USERS:

        event = make_api_event(
            "risk",
            user_id,
            token=tokens[user_id]
        )

        response = pipeline[
            "api"
        ].lambda_handler(event, None)

        assert response["statusCode"] == 200

        latest = json.loads(response["body"])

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
            f"[PASS] Latest risk: {user_id} | "
            f"Score: {latest['score']} | "
            f"Level: {latest['level']}"
        )

    # STEP J: Reject unauthorized risk requests

    response = pipeline[
        "api"
    ].lambda_handler(
        make_api_event(
            "risk",
            "suresh_60"
        ),
        None
    )

    assert response["statusCode"] == 401

    print("[PASS] Missing JWT rejected")

    # STEP K: Reject cross-user risk access

    response = pipeline[
        "api"
    ].lambda_handler(
        make_api_event(
            "risk",
            "suresh_60",
            token=tokens["riya_25"]
        ),
        None
    )

    assert response["statusCode"] == 403

    print("[PASS] Cross-user risk access rejected")

    # STEP L: Reject cross-user history access

    response = pipeline[
        "api"
    ].lambda_handler(
        make_api_event(
            "history",
            "suresh_60",
            token=tokens["riya_25"]
        ),
        None
    )

    assert response["statusCode"] == 403

    print("[PASS] Cross-user history access rejected")

    # STEP M: Reject unauthorized wearable writes

    record = next(
        item
        for item in records
        if item["user_id"] == "suresh_60"
    )

    malicious_record = {
        **record,
        "resting_hr": 250
    }

    response = pipeline[
        "ingest"
    ].lambda_handler(
        make_ingest_event(
            malicious_record,
            tokens["riya_25"]
        ),
        None
    )

    assert response["statusCode"] == 403

    response = pipeline[
        "ingest"
    ].lambda_handler(
        make_ingest_event(malicious_record),
        None
    )

    assert response["statusCode"] == 401

    # Verify no unauthorized record was changed

    final_readings = scan_all(
        pipeline["readings_table"]
    )

    before = {
        (item["user_id"], item["date"]): item
        for item in stored_readings
    }

    after = {
        (item["user_id"], item["date"]): item
        for item in final_readings
    }

    assert before == after

    print("[PASS] Unauthorized wearable writes blocked")

    # STEP N: Final summary

    print("\n" + "=" * 55)
    print("FROSTPULSE PIPELINE TEST PASSED")
    print("=" * 55)

    print("Authenticated users: 4")
    print("Simulation days: 45")
    print("Physiological readings: 180")
    print("Weather records: 45")
    print("Calibration records: 28")
    print("Calculated scores: 152")
    print("Total score records: 180")
    print("JWT authentication verified")
    print("User ownership verified")
    print("Unauthorized writes blocked")
    print("No real AWS writes or notifications")
    print("=" * 55)


# ==================================================
# 7. SIGNUP TO LOGIN TO INGEST INTEGRATION
# ==================================================

def test_new_user_authentication_flow(pipeline):

    credentials = {
        "user_id": "integration_user_30",
        "name": "Integration User",
        "age": 30,
        "password": "IntegrationTest123!"
    }

    # Signup

    response = pipeline[
        "signup"
    ].lambda_handler(
        {"body": json.dumps(credentials)},
        None
    )

    assert response["statusCode"] == 200

    signup_body = json.loads(response["body"])

    assert signup_body["user_id"] == credentials["user_id"]

    # Verify stored password is hashed

    stored_user = pipeline[
        "users_table"
    ].get_item(
        Key={"user_id": credentials["user_id"]}
    )["Item"]

    assert (
        stored_user["password_hash"]
        != credentials["password"]
    )

    assert "password" not in stored_user

    # Duplicate signup

    response = pipeline[
        "signup"
    ].lambda_handler(
        {"body": json.dumps(credentials)},
        None
    )

    assert response["statusCode"] == 409

    # Login

    response = pipeline[
        "login"
    ].lambda_handler(
        {
            "body": json.dumps({
                "user_id": credentials["user_id"],
                "password": credentials["password"]
            })
        },
        None
    )

    assert response["statusCode"] == 200

    login_body = json.loads(response["body"])

    token = login_body["token"]

    # Submit authenticated reading

    record = {
        "user_id": credentials["user_id"],
        "timestamp": "2026-12-15T07:00:00",
        "resting_hr": 72,
        "hrv": 48,
        "bp_sys": 120,
        "bp_dia": 80,
        "sleep_hours": 7.5
    }

    response = pipeline[
        "ingest"
    ].lambda_handler(
        make_ingest_event(record, token),
        None
    )

    assert response["statusCode"] == 200

    stored_reading = pipeline[
        "readings_table"
    ].get_item(
        Key={
            "user_id": credentials["user_id"],
            "date": "2026-12-15"
        }
    )

    assert "Item" in stored_reading

    # A new user does not yet have a risk score

    response = pipeline[
        "api"
    ].lambda_handler(
        make_api_event(
            "risk",
            credentials["user_id"],
            token=token
        ),
        None
    )

    assert response["statusCode"] == 404

    # Wrong password must be rejected

    response = pipeline[
        "login"
    ].lambda_handler(
        {
            "body": json.dumps({
                "user_id": credentials["user_id"],
                "password": "WrongPassword123!"
            })
        },
        None
    )

    assert response["statusCode"] == 401

    print("[PASS] New user signup")
    print("[PASS] Password hashing")
    print("[PASS] Duplicate signup rejected")
    print("[PASS] Login and JWT issuance")
    print("[PASS] Authenticated wearable submission")
    print("[PASS] Wrong password rejected")
