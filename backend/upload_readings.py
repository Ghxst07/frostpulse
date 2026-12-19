"""STEP 5 - send post_payloads.json through the REAL API (proves API Gateway + winter-ingest).

    export WINTER_API_URL=https://xxxx.execute-api.ap-south-1.amazonaws.com
    export INGEST_KEY=...                        # only if winter-ingest checks x-api-key
    python backend/upload_readings.py --dry-run
    python backend/upload_readings.py --user suresh_60 --limit 5      # small test first
    python backend/upload_readings.py                                  # all 180

Safe to re-run: the same user_id + date just overwrites the same row.
The key is never printed.
"""
import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

DEFAULT_PAYLOADS = "data-generator/winter_risk/out/post_payloads.json"


def http_json(method, url, body=None, headers=None, timeout=15):
    data = json.dumps(body).encode() if body is not None else None
    hdrs = {"content-type": "application/json"}
    hdrs.update(headers or {})
    req = urllib.request.Request(url, data=data, method=method, headers=hdrs)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
            return r.status, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {"raw": raw}


def post_reading(api_url, payload, key=None, retries=3, sleep=time.sleep):
    """POST one reading. Retries on 429 / 5xx / network errors with backoff. Returns (status, body)."""
    headers = {"x-api-key": key} if key else {}
    url = api_url.rstrip("/") + "/readings"
    delay = 1.0
    for attempt in range(retries + 1):
        try:
            status, body = http_json("POST", url, payload, headers)
        except (urllib.error.URLError, TimeoutError) as e:
            status, body = 0, {"error": str(e)}
        if status not in (0, 429) and status < 500:
            return status, body
        if attempt < retries:
            sleep(delay)
            delay *= 2
    return status, body


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--payloads", default=DEFAULT_PAYLOADS)
    ap.add_argument("--api-url", default=os.environ.get("WINTER_API_URL"))
    ap.add_argument("--key", default=os.environ.get("INGEST_KEY"))
    ap.add_argument("--user", help="only this user_id")
    ap.add_argument("--limit", type=int, help="only the first N payloads (after filtering)")
    ap.add_argument("--pause", type=float, default=0.15, help="seconds between requests (throttle friendly)")
    ap.add_argument("--dry-run", action="store_true")
    args = ap.parse_args()

    payloads = json.loads(Path(args.payloads).read_text())
    if args.user:
        payloads = [p for p in payloads if p["user_id"] == args.user]
    if args.limit:
        payloads = payloads[: args.limit]
    print(f"{len(payloads)} payload(s) from {args.payloads}")

    if args.dry_run:
        print("Dry run. First payload:", json.dumps(payloads[0]) if payloads else "none")
        return 0
    if not args.api_url:
        print("Set WINTER_API_URL or pass --api-url (the HTTP API invoke URL, no trailing /readings).")
        return 2

    ok, failed = 0, []
    for i, p in enumerate(payloads, 1):
        status, body = post_reading(args.api_url, p, args.key)
        if status == 200:
            ok += 1
        else:
            failed.append((p["user_id"], p["timestamp"][:10], status, body))
        if i % 20 == 0:
            print(f"  {i}/{len(payloads)} sent ({ok} ok, {len(failed)} failed)")
        time.sleep(args.pause)

    print(f"\nDone: {ok} ok, {len(failed)} failed.")
    for f in failed[:10]:
        print("  FAILED", f)
    if failed:
        hint = {401: "401 means the x-api-key is missing/wrong.",
                400: "400 means validation failed (user_id or value range).",
                403: "403 or CORS/route problem: check the route exists.",
                0: "0 means no connection: check WINTER_API_URL."}
        codes = {f[2] for f in failed}
        for c, msg in hint.items():
            if c in codes:
                print(" ", msg)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
