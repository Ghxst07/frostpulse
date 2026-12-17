
import os
import json
import math
import boto3

from decimal import Decimal
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo
from urllib.request import urlopen
from urllib.parse import urlencode

from weather import demo_cold_snap

dynamodb = boto3.resource("dynamodb")

table = dynamodb.Table(
    os.getenv("WEATHER_TABLE", "winter-weather")
)

LOCATION = os.getenv("LOCATION", "Lucknow")
LATITUDE = float(os.getenv("LATITUDE", "26.85"))
LONGITUDE = float(os.getenv("LONGITUDE", "80.95"))

IST = ZoneInfo("Asia/Kolkata")


def fetch_json(url, params):

    full_url = f"{url}?{urlencode(params)}"

    with urlopen(full_url, timeout=20) as response:
        return json.loads(response.read().decode("utf-8"))


def number(value):

    value = float(value)

    if not math.isfinite(value):
        raise ValueError("Invalid weather value")

    return Decimal(str(value))


def store_weather(date, tmean, tmin, pm25, source):

    item = {
        "location": LOCATION,
        "date": date,
        "tmean": number(tmean),
        "tmin": number(tmin),
        "pm25": number(pm25),
        "source": source,
        "updated_at": datetime.now(IST).isoformat()
    }

    table.put_item(Item=item)

    return item


def load_demo(event):

    start = event.get("start", "2026-11-01")
    days = int(event.get("days", 45))
    seed = int(event.get("seed", 1))

    if not 1 <= days <= 365:
        raise ValueError("days must be between 1 and 365")

    df = demo_cold_snap(
        days=days,
        start=start,
        seed=seed
    )

    count = 0

    for _, row in df.iterrows():

        store_weather(
            date=row["date"].strftime("%Y-%m-%d"),
            tmean=row["tmean"],
            tmin=row["tmin"],
            pm25=row["pm25"],
            source="synthetic_demo"
        )

        count += 1

    return {
        "mode": "demo",
        "records_written": count,
        "location": LOCATION
    }


def load_live():

    today = datetime.now(IST).date()

    yesterday = today - timedelta(days=1)

    weather = fetch_json(
        "https://api.open-meteo.com/v1/forecast",
        {
            "latitude": LATITUDE,
            "longitude": LONGITUDE,
            "daily": (
                "temperature_2m_mean,"
                "temperature_2m_min"
            ),
            "timezone": "Asia/Kolkata",
            "past_days": 1,
            "forecast_days": 1
        }
    )

    air = fetch_json(
        "https://air-quality-api.open-meteo.com/v1/air-quality",
        {
            "latitude": LATITUDE,
            "longitude": LONGITUDE,
            "hourly": "pm2_5",
            "timezone": "Asia/Kolkata",
            "past_days": 1,
            "forecast_days": 1
        }
    )

    daily = weather["daily"]
    hourly = air["hourly"]

    count = 0

    for i, date in enumerate(daily["time"]):

        if date not in {
            yesterday.isoformat(),
            today.isoformat()
        }:
            continue

        pm_values = [
            float(value)
            for time, value in zip(
                hourly["time"],
                hourly["pm2_5"]
            )
            if time.startswith(date)
            and value is not None
            and math.isfinite(float(value))
        ]

        if not pm_values:
            raise ValueError(
                f"Missing PM2.5 data for {date}"
            )

        pm25 = sum(pm_values) / len(pm_values)

        store_weather(
            date=date,
            tmean=daily["temperature_2m_mean"][i],
            tmin=daily["temperature_2m_min"][i],
            pm25=round(pm25, 1),
            source="open_meteo_model"
        )

        count += 1

    return {
        "mode": "live",
        "records_written": count,
        "location": LOCATION
    }


def lambda_handler(event, context):

    mode = event.get(
        "mode",
        os.getenv("WEATHER_MODE", "demo")
    )

    if mode == "demo":
        result = load_demo(event)

    elif mode == "live":
        result = load_live()

    else:
        raise ValueError("Invalid weather mode")

    return {
        "statusCode": 200,
        "body": json.dumps(result)
    }
