
import importlib.util
import json
import sys

from decimal import Decimal
from pathlib import Path
from datetime import datetime, timedelta, timezone

import boto3
import pytest
import jwt

from moto import mock_aws


# ==================================================
# CONFIGURATION
# ==================================================

BACKEND_DIR = Path(__file__).resolve().parents[1]

API_DIR = BACKEND_DIR / "lambdas" / "api"
SHARED_DIR = BACKEND_DIR / "shared"

sys.path.insert(0, str(SHARED_DIR))

import auth_utils


# ==================================================
# MOCK AWS ENVIRONMENT
# ==================================================

@pytest.fixture
def api_setup(monkeypatch):

    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    monkeypatch.setenv("SCORES_TABLE", "winter-scores")

    auth_utils.get_jwt_secret.cache_clear()

    with mock_aws():

        dynamodb = boto3.resource(
            "dynamodb",
            region_name="ap-south-1"
        )

        table = dynamodb.create_table(
            TableName="winter-scores",
            KeySchema=[
                {
                    "AttributeName": "user_id",
                    "KeyType": "HASH"
                },
                {
                    "AttributeName": "date",
                    "KeyType": "RANGE"
                }
            ],
            AttributeDefinitions=[
                {
                    "AttributeName": "user_id",
                    "AttributeType": "S"
                },
                {
                    "AttributeName": "date",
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
            SecretString="mock-api-test-secret-" * 5
        )

        # Insert synthetic risk records

        records = [
            ("2026-11-27", "1.5", "Normal"),
            ("2026-11-28", "4.2", "Elevated"),
            ("2026-11-29", "8.7", "High")
        ]

        for day, score, level in records:

            table.put_item(
                Item={
                    "user_id": "suresh_60",
                    "date": day,
                    "status": "ok",
                    "score": Decimal(score),
                    "level": level,
                    "factors": [],
                    "explanation": "Synthetic test data."
                }
            )

        # Load API Lambda

        spec = importlib.util.spec_from_file_location(
            "winter_api_handler",
            API_DIR / "lambda_function.py"
        )

        module = importlib.util.module_from_spec(spec)

        spec.loader.exec_module(module)

        yield module, table

    auth_utils.get_jwt_secret.cache_clear()


# ==================================================
# REQUEST EVENT HELPER
# ==================================================

def make_event(
    endpoint,
    user_id="suresh_60",
    params=None,
    method="GET",
    authenticated=True,
    token_user_id=None,
    token=None
):

    headers = {}

    if authenticated:

        if token is None:

            token = auth_utils.create_token(
                token_user_id or user_id
            )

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
                "method": method
            }
        }
    }


# ==================================================
# 1. FETCH LATEST RISK
# ==================================================

def test_latest_risk(api_setup):

    module, table = api_setup

    result = module.lambda_handler(
        make_event("risk"),
        None
    )

    assert result["statusCode"] == 200

    body = json.loads(result["body"])

    assert body["user_id"] == "suresh_60"
    assert body["date"] == "2026-11-29"
    assert float(body["score"]) == 8.7
    assert body["level"] == "High"


# ==================================================
# 2. FETCH HISTORY
# ==================================================

def test_history(api_setup):

    module, table = api_setup

    result = module.lambda_handler(
        make_event(
            "history",
            params={"days": "45"}
        ),
        None
    )

    assert result["statusCode"] == 200

    body = json.loads(result["body"])

    assert body["count"] == 3
    assert len(body["history"]) == 3

    dates = [
        item["date"]
        for item in body["history"]
    ]

    assert dates == sorted(dates)


# ==================================================
# 3. USER WITHOUT RISK DATA
# ==================================================

def test_unknown_user(api_setup):

    module, table = api_setup

    result = module.lambda_handler(
        make_event(
            "risk",
            user_id="unknown_user"
        ),
        None
    )

    assert result["statusCode"] == 404


# ==================================================
# 4. INVALID HISTORY DAYS
# ==================================================

def test_invalid_days(api_setup):

    module, table = api_setup

    result = module.lambda_handler(
        make_event(
            "history",
            params={"days": "-5"}
        ),
        None
    )

    assert result["statusCode"] == 400


# ==================================================
# 5. INVALID HTTP METHOD
# ==================================================

def test_invalid_http_method(api_setup):

    module, table = api_setup

    result = module.lambda_handler(
        make_event(
            "risk",
            method="POST"
        ),
        None
    )

    assert result["statusCode"] == 405


# ==================================================
# 6. MISSING JWT - RISK
# ==================================================

def test_risk_without_token(api_setup):

    module, table = api_setup

    result = module.lambda_handler(
        make_event(
            "risk",
            authenticated=False
        ),
        None
    )

    assert result["statusCode"] == 401


# ==================================================
# 7. MISSING JWT - HISTORY
# ==================================================

def test_history_without_token(api_setup):

    module, table = api_setup

    result = module.lambda_handler(
        make_event(
            "history",
            authenticated=False
        ),
        None
    )

    assert result["statusCode"] == 401


# ==================================================
# 8. INVALID JWT
# ==================================================

def test_invalid_token(api_setup):

    module, table = api_setup

    result = module.lambda_handler(
        make_event(
            "risk",
            token="invalid-token"
        ),
        None
    )

    assert result["statusCode"] == 401


# ==================================================
# 9. EXPIRED JWT
# ==================================================

def test_expired_token(api_setup):

    module, table = api_setup

    now = datetime.now(timezone.utc)

    expired_token = jwt.encode(
        {
            "sub": "suresh_60",
            "user_id": "suresh_60",
            "iat": now - timedelta(hours=25),
            "exp": now - timedelta(hours=1),
            "iss": auth_utils.JWT_ISSUER,
            "aud": auth_utils.JWT_AUDIENCE
        },
        auth_utils.get_jwt_secret(),
        algorithm="HS256"
    )

    result = module.lambda_handler(
        make_event(
            "risk",
            token=expired_token
        ),
        None
    )

    assert result["statusCode"] == 401


# ==================================================
# 10. UNAUTHORIZED ACCESS TO ANOTHER USER'S RISK
# ==================================================

def test_cross_user_risk_access(api_setup):

    module, table = api_setup

    result = module.lambda_handler(
        make_event(
            "risk",
            user_id="suresh_60",
            token_user_id="riya_25"
        ),
        None
    )

    assert result["statusCode"] == 403


# ==================================================
# 11. UNAUTHORIZED ACCESS TO ANOTHER USER'S HISTORY
# ==================================================

def test_cross_user_history_access(api_setup):

    module, table = api_setup

    result = module.lambda_handler(
        make_event(
            "history",
            user_id="suresh_60",
            token_user_id="riya_25"
        ),
        None
    )

    assert result["statusCode"] == 403
