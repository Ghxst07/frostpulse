
import sys
from pathlib import Path

import pandas as pd
import pytest

SCORE_DIR = (
    Path(__file__).resolve().parents[1]
    / "lambdas"
    / "score"
)

sys.path.insert(0, str(SCORE_DIR))

from scorer import score_day


@pytest.fixture
def history():
    return pd.DataFrame([
        {
            "resting_hr": 65,
            "hrv_rmssd": 50,
            "bp_sys": 115,
            "sleep_hours": 7.5
        }
        for _ in range(14)
    ])


@pytest.fixture
def normal_reading():
    return {
        "resting_hr": 65,
        "hrv_rmssd": 50,
        "bp_sys": 115,
        "sleep_hours": 7.5
    }


@pytest.fixture
def normal_weather():
    return {
        "tmean": 18,
        "tmin": 12,
        "prev_tmean": 18,
        "pm25": 60
    }


def test_calibrating(
    history, normal_reading, normal_weather
):
    result = score_day(
        history.iloc[:5],
        normal_reading,
        normal_weather
    )

    assert result["status"] == "calibrating"
    assert result["score"] is None


def test_normal_risk(
    history, normal_reading, normal_weather
):
    result = score_day(
        history,
        normal_reading,
        normal_weather
    )

    assert result["status"] == "ok"
    assert result["level"] == "Normal"
    assert 0 <= result["score"] < 3


def test_elevated_risk(
    history, normal_reading, normal_weather
):
    reading = {
        **normal_reading,
        "bp_sys": 130
    }

    result = score_day(
        history,
        reading,
        normal_weather
    )

    assert result["status"] == "ok"
    assert result["level"] == "Elevated"
    assert 3 <= result["score"] < 6


def test_high_risk(history):

    reading = {
        "resting_hr": 90,
        "hrv_rmssd": 15,
        "bp_sys": 150,
        "sleep_hours": 4
    }

    weather = {
        "tmean": 8,
        "tmin": 2,
        "prev_tmean": 18,
        "pm25": 250
    }

    result = score_day(
        history,
        reading,
        weather
    )

    assert result["status"] == "ok"
    assert result["level"] == "High"
    assert result["score"] >= 6



def test_vulnerability_effect(
    history, normal_reading, normal_weather
):
    stressed_reading = {
        **normal_reading,
        "resting_hr": 80,
        "hrv_rmssd": 30,
        "bp_sys": 135,
        "sleep_hours": 5.5
    }

    cold_weather = {
        "tmean": 8,
        "tmin": 2,
        "prev_tmean": 18,
        "pm25": 200
    }

    healthy = score_day(
        history,
        stressed_reading,
        cold_weather,
        profile={
            "age": 25,
            "hypertension": False
        }
    )

    vulnerable = score_day(
        history,
        stressed_reading,
        cold_weather,
        profile={
            "age": 60,
            "hypertension": True
        }
    )

    print("Healthy score:", healthy["score"])
    print("Vulnerable score:", vulnerable["score"])

    assert healthy["status"] == "ok"
    assert vulnerable["status"] == "ok"

    assert vulnerable["score"] > healthy["score"]
