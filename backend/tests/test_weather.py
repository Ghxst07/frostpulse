
import importlib.util
import json
from pathlib import Path

import boto3
import pytest
from moto import mock_aws


WEATHER_DIR = (
    Path(__file__).resolve().parents[1]
    / "lambdas"
    / "weather"
)


@pytest.fixture
def weather_setup(monkeypatch):

    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    monkeypatch.setenv("WEATHER_TABLE", "winter-weather")
    monkeypatch.setenv("LOCATION", "Lucknow")

    with mock_aws():

        dynamodb = boto3.resource(
            "dynamodb",
            region_name="ap-south-1"
        )

        table = dynamodb.create_table(
            TableName="winter-weather",
            KeySchema=[
                {
                    "AttributeName": "location",
                    "KeyType": "HASH"
                },
                {
                    "AttributeName": "date",
                    "KeyType": "RANGE"
                }
            ],
            AttributeDefinitions=[
                {
                    "AttributeName": "location",
                    "AttributeType": "S"
                },
                {
                    "AttributeName": "date",
                    "AttributeType": "S"
                }
            ],
            BillingMode="PAY_PER_REQUEST"
        )

        monkeypatch.syspath_prepend(str(WEATHER_DIR))

        spec = importlib.util.spec_from_file_location(
            "winter_weather_handler",
            WEATHER_DIR / "lambda_function.py"
        )

        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)

        yield module, table


def test_demo_weather_execution(weather_setup):

    module, table = weather_setup

    result = module.lambda_handler(
        {
            "mode": "demo",
            "start": "2026-11-01",
            "days": 45,
            "seed": 1
        },
        None
    )

    assert result["statusCode"] == 200


def test_weather_record_count(weather_setup):

    module, table = weather_setup

    module.lambda_handler(
        {
            "mode": "demo",
            "start": "2026-11-01",
            "days": 45,
            "seed": 1
        },
        None
    )

    records = table.scan()["Items"]

    assert len(records) == 45


def test_weather_record_schema(weather_setup):

    module, table = weather_setup

    module.lambda_handler(
        {
            "mode": "demo",
            "start": "2026-11-01",
            "days": 1,
            "seed": 1
        },
        None
    )

    item = table.get_item(
        Key={
            "location": "Lucknow",
            "date": "2026-11-01"
        }
    )["Item"]

    required_fields = {
        "location",
        "date",
        "tmean",
        "tmin",
        "pm25",
        "source"
    }

    assert required_fields.issubset(item.keys())

    assert item["source"] == "synthetic_demo"
    assert item["tmin"] <= item["tmean"]
    assert item["pm25"] >= 0


def test_weather_duplicate_prevention(weather_setup):

    module, table = weather_setup

    event = {
        "mode": "demo",
        "start": "2026-11-01",
        "days": 45,
        "seed": 1
    }

    module.lambda_handler(event, None)
    module.lambda_handler(event, None)

    records = table.scan()["Items"]

    assert len(records) == 45


def test_weather_cold_snap(weather_setup):

    module, table = weather_setup

    module.lambda_handler(
        {
            "mode": "demo",
            "start": "2026-11-01",
            "days": 45,
            "seed": 1
        },
        None
    )

    normal_day = table.get_item(
        Key={
            "location": "Lucknow",
            "date": "2026-11-01"
        }
    )["Item"]

    cold_day = table.get_item(
        Key={
            "location": "Lucknow",
            "date": "2026-11-29"
        }
    )["Item"]

    assert cold_day["tmean"] < normal_day["tmean"]
    assert cold_day["pm25"] > normal_day["pm25"]
