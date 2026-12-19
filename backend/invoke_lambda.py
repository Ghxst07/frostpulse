"""Invoke any Lambda from your terminal and show what happened.

    python backend/invoke_lambda.py winter-score '{"user_id": "suresh_60", "date": "2026-11-29"}'

IMPORTANT: the event keys depend on how winter-score's handler reads its event.
Open the handler, find the lines that read `event[...]` / `event.get(...)`, and use those keys.
"""
import base64
import json
import sys

REGION = "ap-south-1"


def invoke(function_name, event, region=REGION):
    """Returns (status_code, function_error, parsed_payload, log_tail_text)."""
    import boto3
    client = boto3.client("lambda", region_name=region)
    resp = client.invoke(FunctionName=function_name, Payload=json.dumps(event).encode(), LogType="Tail")
    raw = resp["Payload"].read().decode() or "null"
    try:
        payload = json.loads(raw)
    except ValueError:
        payload = raw
    logs = base64.b64decode(resp.get("LogResult", "")).decode(errors="replace")
    return resp["StatusCode"], resp.get("FunctionError"), payload, logs


def main():
    if len(sys.argv) != 3:
        print(__doc__)
        return 2
    name, event = sys.argv[1], json.loads(sys.argv[2])
    status, err, payload, logs = invoke(name, event)
    print("HTTP status:", status)
    if err:
        print("FUNCTION ERROR:", err)
    print("Response:", json.dumps(payload, indent=1) if not isinstance(payload, str) else payload)
    print("\n--- last log lines ---")
    print(logs[-2500:])
    return 1 if err else 0


if __name__ == "__main__":
    sys.exit(main())
