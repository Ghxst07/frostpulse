
import importlib.util
import json

from decimal import Decimal
from pathlib import Path

import boto3
import pytest

from moto import mock_aws


API_DIR = (
    Path(__file__).resolve().parents[1]
    / "lambdas"
    / "api"
)


@pytest.fixture
def api_setup(monkeypatch):

    monkeypatch.setenv(
        "AWS_ACCESS_KEY_ID", "testing"
    )
    monkeypatch.setenv(
        "AWS_SECRET_ACCESS_KEY", "testing"
    )
    monkeypatch.setenv(
        "AWS_SESSION_TOKEN", "testing"
    )
    monkeypatch.setenv(
        "AWS_DEFAULT_REGION", "ap-south-1"
    )
    monkeypatch.setenv(
        "SCORES_TABLE", "winter-scores"
    )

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

        spec = importlib.util.spec_from_file_location(
            "winter_api_handler",
            API_DIR / "lambda_function.py"
        )

        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        yield module, table


def make_event(
    endpoint,
    user_id="suresh_60",
    params=None,
    method="GET"
):

    return {
        "rawPath": f"/{endpoint}/{user_id}",
        "pathParameters": {
            "user_id": user_id
        },
        "queryStringParameters": params or {},
        "requestContext": {
            "http": {
                "method": method
            }
        }
    }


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
