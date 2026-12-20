
import json
import sys
import importlib.util

from pathlib import Path
from datetime import datetime, timedelta, timezone
from unittest.mock import patch, MagicMock

import pytest
import jwt


# ==================================================
# CONFIGURATION
# ==================================================

BACKEND_DIR = Path(__file__).resolve().parents[1]

LAMBDA_PATH = (
    BACKEND_DIR
    / "lambdas"
    / "ingest"
    / "lambda_function.py"
)

SHARED_DIR = BACKEND_DIR / "shared"

sys.path.insert(0, str(SHARED_DIR))

import auth_utils


# ==================================================
# MOCK AWS ENVIRONMENT
# ==================================================

@pytest.fixture
def ingestion_module():

    with patch("boto3.resource") as mock_resource:

        with patch.object(
            auth_utils,
            "get_jwt_secret",
            return_value="mock-ingest-secret-" * 5
        ):

            mock_table = MagicMock()

            mock_resource.return_value.Table.return_value = (
                mock_table
            )

            spec = importlib.util.spec_from_file_location(
                "winter_ingest",
                LAMBDA_PATH
            )

            module = importlib.util.module_from_spec(spec)

            spec.loader.exec_module(module)

            yield module, mock_table


# ==================================================
# SAMPLE WEARABLE PAYLOAD
# ==================================================

def valid_payload():

    return {
        "user_id": "test_user",
        "timestamp": "2026-11-29T07:00:00",
        "resting_hr": 70,
        "hrv": 40,
        "bp_sys": 120,
        "bp_dia": 80,
        "sleep_hours": 7
    }


# ==================================================
# AUTHENTICATED REQUEST HELPER
# ==================================================

def make_event(
    payload=None,
    authenticated=True,
    token_user_id="test_user",
    token=None
):

    if payload is None:
        payload = valid_payload()

    headers = {
        "Content-Type": "application/json"
    }

    if authenticated:

        if token is None:

            token = auth_utils.create_token(
                token_user_id
            )

        headers["Authorization"] = f"Bearer {token}"

    return {
        "body": (
            payload
            if isinstance(payload, str)
            else json.dumps(payload)
        ),
        "headers": headers
    }


# ==================================================
# 1. VALID WEARABLE READING
# ==================================================

def test_valid_reading(ingestion_module):

    module, table = ingestion_module

    result = module.lambda_handler(
        make_event(),
        None
    )

    assert result["statusCode"] == 200

    table.put_item.assert_called_once()

    item = table.put_item.call_args.kwargs["Item"]

    assert item["user_id"] == "test_user"
    assert item["date"] == "2026-11-29"
    assert item["hrv_rmssd"] == 40


# ==================================================
# 2. MISSING REQUIRED FIELD
# ==================================================

def test_missing_field(ingestion_module):

    module, table = ingestion_module

    payload = valid_payload()

    del payload["resting_hr"]

    result = module.lambda_handler(
        make_event(payload),
        None
    )

    assert result["statusCode"] == 400

    table.put_item.assert_not_called()


# ==================================================
# 3. INVALID HEART RATE
# ==================================================

def test_invalid_heart_rate(ingestion_module):

    module, table = ingestion_module

    payload = valid_payload()

    payload["resting_hr"] = -10

    result = module.lambda_handler(
        make_event(payload),
        None
    )

    assert result["statusCode"] == 400

    table.put_item.assert_not_called()


# ==================================================
# 4. INVALID JSON
# ==================================================

def test_invalid_json(ingestion_module):

    module, table = ingestion_module

    result = module.lambda_handler(
        make_event("invalid JSON"),
        None
    )

    assert result["statusCode"] == 400

    table.put_item.assert_not_called()


# ==================================================
# 5. INVALID SLEEP HOURS
# ==================================================

def test_invalid_sleep_hours(ingestion_module):

    module, table = ingestion_module

    payload = valid_payload()

    payload["sleep_hours"] = 30

    result = module.lambda_handler(
        make_event(payload),
        None
    )

    assert result["statusCode"] == 400

    table.put_item.assert_not_called()


# ==================================================
# 6. MISSING JWT
# ==================================================

def test_missing_token(ingestion_module):

    module, table = ingestion_module

    result = module.lambda_handler(
        make_event(authenticated=False),
        None
    )

    assert result["statusCode"] == 401

    table.put_item.assert_not_called()


# ==================================================
# 7. INVALID JWT
# ==================================================

def test_invalid_token(ingestion_module):

    module, table = ingestion_module

    result = module.lambda_handler(
        make_event(token="invalid-token"),
        None
    )

    assert result["statusCode"] == 401

    table.put_item.assert_not_called()


# ==================================================
# 8. EXPIRED JWT
# ==================================================

def test_expired_token(ingestion_module):

    module, table = ingestion_module

    now = datetime.now(timezone.utc)

    expired_token = jwt.encode(
        {
            "sub": "test_user",
            "user_id": "test_user",
            "iat": now - timedelta(hours=25),
            "exp": now - timedelta(hours=1),
            "iss": auth_utils.JWT_ISSUER,
            "aud": auth_utils.JWT_AUDIENCE
        },
        auth_utils.get_jwt_secret(),
        algorithm="HS256"
    )

    result = module.lambda_handler(
        make_event(token=expired_token),
        None
    )

    assert result["statusCode"] == 401

    table.put_item.assert_not_called()


# ==================================================
# 9. CROSS-USER DATA SUBMISSION
# ==================================================

def test_cross_user_submission(ingestion_module):

    module, table = ingestion_module

    payload = valid_payload()

    payload["user_id"] = "another_user"

    result = module.lambda_handler(
        make_event(
            payload,
            token_user_id="test_user"
        ),
        None
    )

    assert result["statusCode"] == 403

    table.put_item.assert_not_called()


# ==================================================
# 10. ZERO HRV REJECTION
# ==================================================

def test_zero_hrv(ingestion_module):

    module, table = ingestion_module

    payload = valid_payload()

    payload["hrv"] = 0

    result = module.lambda_handler(
        make_event(payload),
        None
    )

    assert result["statusCode"] == 400

    table.put_item.assert_not_called()


# ==================================================
# 11. ALTERNATIVE HRV FIELD
# ==================================================

def test_hrv_rmssd_field(ingestion_module):

    module, table = ingestion_module

    payload = valid_payload()

    del payload["hrv"]

    payload["hrv_rmssd"] = 45

    result = module.lambda_handler(
        make_event(payload),
        None
    )

    assert result["statusCode"] == 200

    table.put_item.assert_called_once()

    item = table.put_item.call_args.kwargs["Item"]

    assert item["hrv_rmssd"] == 45


# ==================================================
# 12. INVALID BLOOD PRESSURE
# ==================================================

def test_invalid_blood_pressure(ingestion_module):

    module, table = ingestion_module

    payload = valid_payload()

    payload["bp_sys"] = 80
    payload["bp_dia"] = 120

    result = module.lambda_handler(
        make_event(payload),
        None
    )

    assert result["statusCode"] == 400

    table.put_item.assert_not_called()
