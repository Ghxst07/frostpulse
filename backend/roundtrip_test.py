"""STEP 6 - the Day 2 checkpoint: one reading goes through the whole live system.

    export WINTER_API_URL=https://xxxx.execute-api.ap-south-1.amazonaws.com
    export INGEST_KEY=...
    python backend/roundtrip_test.py \
        --event-template '{"user_id": "{user_id}", "date": "{date}"}'

What it does (default: suresh_60 on 2026-12-15, the last day we have weather for):
  1. POST a deliberately extreme reading through API Gateway -> winter-ingest -> DynamoDB
  2. Invoke the scoring Lambda for that user/date
  3. GET /risk/{user_id} and check the new day shows up with a High-looking score
  4. With --restore, POST the original reading back so your demo data stays clean

Use --event-template to match how winter-score's handler reads its event.
"""
import argparse
import json
import os
import sys
from pathlib import Path

from upload_readings import DEFAULT_PAYLOADS, http_json, post_reading

EXTREME = {"resting_hr": 98.0, "hrv": 12.0, "bp_sys": 182, "bp_dia": 104, "sleep_hours": 4.5}


def build_event(template: str, user_id: str, date: str) -> dict:
    return json.loads(template.replace("{user_id}", user_id).replace("{date}", date))


def run_roundtrip(post_fn, invoke_fn, get_fn, user_id, date, event_template):
    """Pure logic with injected functions so it can be tested without AWS.
    Returns (ok: bool, messages: list[str])."""
    msgs = []
    payload = {"user_id": user_id, "timestamp": f"{date}T07:00:00", **EXTREME}

    status, body = post_fn(payload)
    msgs.append(f"1. POST /readings -> {status} {body}")
    if status != 200:
        return False, msgs + ["   Stopped: ingest failed. Check API URL, x-api-key, CORS/route, winter-ingest logs."]

    status, err, resp, _logs = invoke_fn(build_event(event_template, user_id, date))
    msgs.append(f"2. winter-score invoke -> status {status}, error {err}")
    if err or status != 200:
        return False, msgs + [f"   Stopped: scoring failed: {resp}. See CloudWatch /aws/lambda/winter-score."]

    status, risk = get_fn(user_id)
    msgs.append(f"3. GET /risk/{user_id} -> {status}")
    if status != 200 or not isinstance(risk, dict):
        return False, msgs + [f"   Stopped: read route failed: {risk}"]

    msgs.append(f"   latest day={risk.get('date')} score={risk.get('score')} level={risk.get('level')}")
    if risk.get("date") != date:
        return False, msgs + [f"   Latest day is not {date}: scoring may have written a different date."]
    if risk.get("status") != "ok" or (risk.get("score") or 0) < 6:
        return False, msgs + ["   Expected a High-looking score from the extreme reading. Check the factors:",
                              f"   {risk.get('factors')}"]
    msgs.append(f"   explanation: {risk.get('explanation')}")
    return True, msgs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--api-url", default=os.environ.get("WINTER_API_URL"))
    ap.add_argument("--key", default=os.environ.get("INGEST_KEY"))
    ap.add_argument("--user", default="suresh_60")
    ap.add_argument("--date", default="2026-12-15")
    ap.add_argument("--function", default="winter-score")
    ap.add_argument("--event-template", default='{"user_id": "{user_id}", "date": "{date}"}')
    ap.add_argument("--restore", action="store_true", help="re-POST the original reading afterwards")
    ap.add_argument("--payloads", default=DEFAULT_PAYLOADS)
    args = ap.parse_args()
    if not args.api_url:
        print("Set WINTER_API_URL or pass --api-url.")
        return 2

    from invoke_lambda import invoke

    ok, msgs = run_roundtrip(
        post_fn=lambda p: post_reading(args.api_url, p, args.key),
        invoke_fn=lambda ev: invoke(args.function, ev),
        get_fn=lambda uid: http_json("GET", f"{args.api_url.rstrip('/')}/risk/{uid}"),
        user_id=args.user, date=args.date, event_template=args.event_template,
    )
    print("\n".join(msgs))
    print("\nRESULT:", "PASS" if ok else "FAIL")

    if args.restore:
        originals = [p for p in json.loads(Path(args.payloads).read_text())
                     if p["user_id"] == args.user and p["timestamp"].startswith(args.date)]
        if originals:
            s, _ = post_reading(args.api_url, originals[0], args.key)
            print(f"Restored original reading -> {s}. Re-run the scoring Lambda for {args.date} to refresh the score.")
        else:
            print("Could not find the original payload to restore.")
    else:
        print("Note: that day's reading was overwritten with an extreme one. Use --restore, "
              "or re-run upload_readings.py, then re-score.")
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
