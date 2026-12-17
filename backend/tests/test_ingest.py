
import json
import sys
import importlib.util

from pathlib import Path
from unittest.mock import patch, MagicMock

import pytest


LAMBDA_PATH = (
    Path(__file__).resolve().parents[1]
    / "lambdas"
    / "ingest"
    / "lambda_function.py"
)


@pytest.fixture
def ingestion_module():

    with patch("boto3.resource") as mock_resource:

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


def test_valid_reading(ingestion_module):

    module, table = ingestion_module

    event = {
        "body": json.dumps(valid_payload())
    }

    result = module.lambda_handler(event, None)

    assert result["statusCode"] == 200

    table.put_item.assert_called_once()

    item = table.put_item.call_args.kwargs["Item"]

    assert item["user_id"] == "test_user"
    assert item["date"] == "2026-11-29"
    assert item["hrv_rmssd"] == 40


def test_missing_field(ingestion_module):

    module, table = ingestion_module

    payload = valid_payload()
    del payload["resting_hr"]

    result = module.lambda_handler(
        {"body": json.dumps(payload)},
        None
    )

    assert result["statusCode"] == 400

    table.put_item.assert_not_called()


def test_invalid_heart_rate(ingestion_module):

    module, table = ingestion_module

    payload = valid_payload()
    payload["resting_hr"] = -10

    result = module.lambda_handler(
        {"body": json.dumps(payload)},
        None
    )

    assert result["statusCode"] == 400

    table.put_item.assert_not_called()


def test_invalid_json(ingestion_module):

    module, table = ingestion_module

    result = module.lambda_handler(
        {"body": "invalid JSON"},
        None
    )

    assert result["statusCode"] == 400

    table.put_item.assert_not_called()


def test_invalid_sleep_hours(ingestion_module):

    module, table = ingestion_module

    payload = valid_payload()
    payload["sleep_hours"] = 30

    result = module.lambda_handler(
        {"body": json.dumps(payload)},
        None
    )

    assert result["statusCode"] == 400

    table.put_item.assert_not_called()
