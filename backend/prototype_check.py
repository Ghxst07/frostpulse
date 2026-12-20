"""Is the prototype actually ready? One command, honest answers.

    aws login                                   # if your session expired
    export WINTER_API_URL=https://xxxx.execute-api.ap-south-1.amazonaws.com   # once Arushi has it
    python backend/prototype_check.py
    python backend/prototype_check.py --skip-api         # before the API exists

Prints PASS / WARN / FAIL / SKIP per check with a hint. Exit code 1 if anything FAILs.
Read-only: it never writes to AWS.
"""
import argparse
import json
import os
import sys
import urllib.error
import urllib.request
from decimal import Decimal

REGION = "ap-south-1"
USERS = ["riya_25", "suresh_60", "anil_45", "meera_52"]
DAYS_PER_USER = 45
LAMBDAS = ["winter-ingest", "winter-weather", "winter-score", "winter-api"]
TOPIC = "winter-alerts"
ORIGIN = "http://localhost:5173"

PASS, WARN, FAIL, SKIP = "PASS", "WARN", "FAIL", "SKIP"


def _scan(table):
    items, kwargs = [], {}
    while True:
        resp = table.scan(**kwargs)
        items.extend(resp.get("Items", []))
        if "LastEvaluatedKey" not in resp:
            return items
        kwargs["ExclusiveStartKey"] = resp["LastEvaluatedKey"]


def _code(exc):
    return getattr(exc, "response", {}).get("Error", {}).get("Code", type(exc).__name__)


# ------------------------------------------------------------------ checks
def check_identity(sts):
    try:
        who = sts.get_caller_identity()
    except Exception as e:
        return [(FAIL, "login", f"{_code(e)}: run `aws login`, then retry")]
    return [(PASS, "login", who["Arn"])]


def check_tables(table_for):
    out = []
    for name in ("winter-readings", "winter-weather", "winter-scores"):
        try:
            items = _scan(table_for(name))
        except Exception as e:
            out.append((FAIL, name, f"{_code(e)}: table missing, wrong region, or no permission"))
            continue

        if name == "winter-weather":
            locs = {}
            for it in items:
                locs[it["location"]] = locs.get(it["location"], 0) + 1
            if set(locs) == {"lucknow"} and locs["lucknow"] >= DAYS_PER_USER:
                out.append((PASS, name, f"{locs['lucknow']} rows under 'lucknow'"))
            elif "lucknow" not in locs:
                out.append((FAIL, name, f"no rows under lowercase 'lucknow' (found {locs or 'nothing'}); run load_weather.py"))
            else:
                out.append((WARN, name, f"locations found: {locs} (the contract says lowercase 'lucknow' only)"))
            continue

        per = {u: 0 for u in USERS}
        for it in items:
            per[it["user_id"]] = per.get(it["user_id"], 0) + 1
        short = {u: n for u, n in per.items() if u in USERS and n < DAYS_PER_USER}
        if not items:
            out.append((FAIL, name, "empty: load it (load_readings.py / run_scores.py)"))
        elif short:
            out.append((WARN, name, f"{len(items)} rows, but fewer than {DAYS_PER_USER} for {short}"))
        else:
            out.append((PASS, name, f"{len(items)} rows ({DAYS_PER_USER} per demo user)"))
    return out


def check_profile_fix(scores_table):
    """The live scorer must apply user profiles: Suresh vulnerability 1.7, Anil 1.2."""
    out, expect = [], {"suresh_60": Decimal("1.7"), "anil_45": Decimal("1.2")}
    for uid, want in expect.items():
        try:
            item = scores_table.get_item(Key={"user_id": uid, "date": "2026-12-01"}).get("Item")
        except Exception as e:
            out.append((FAIL, f"profile:{uid}", _code(e)))
            continue
        if not item:
            out.append((WARN, f"profile:{uid}", "no score for 2026-12-01 yet"))
        elif Decimal(str(item.get("vulnerability", "0"))) == want:
            out.append((PASS, f"profile:{uid}", f"vulnerability {want} applied"))
        else:
            out.append((FAIL, f"profile:{uid}", f"vulnerability is {item.get('vulnerability')}, expected {want}: "
                                                 "these scores were written without the user profile (older code). Re-run scoring with the current lambda_function.py"))
    return out


def check_lambdas(lam):
    out = []
    for fn in LAMBDAS:
        try:
            cfg = lam.get_function_configuration(FunctionName=fn)
        except Exception as e:
            code = _code(e)
            out.append((FAIL, fn, "not created yet" if code == "ResourceNotFoundException" else code))
            continue
        role = cfg["Role"].split("/")[-1]
        detail = f"{cfg.get('Runtime')}, {cfg.get('Timeout')}s, {cfg.get('MemorySize')}MB, role {role}, {len(cfg.get('Layers', []))} layer(s)"
        warns = []
        if cfg.get("Runtime") != "python3.12":
            warns.append("runtime is not python3.12")
        if fn in ("winter-score", "winter-weather") and cfg.get("Timeout", 0) < 30:
            warns.append("timeout under 30s")
        if fn == "winter-score" and not cfg.get("Layers"):
            warns.append("no layer: scorer needs pandas/numpy")
        out.append((WARN if warns else PASS, fn, detail + (" | " + "; ".join(warns) if warns else "")))
    return out


def check_sns(sns):
    try:
        topics = [t["TopicArn"] for t in sns.list_topics().get("Topics", [])]
        arn = next((t for t in topics if t.endswith(":" + TOPIC)), None)
        if not arn:
            return [(FAIL, TOPIC, "topic not created yet")]
        subs = sns.list_subscriptions_by_topic(TopicArn=arn).get("Subscriptions", [])
    except Exception as e:
        return [(FAIL, TOPIC, _code(e))]
    confirmed = [s for s in subs if s["SubscriptionArn"].startswith("arn:")]
    if confirmed:
        return [(PASS, TOPIC, f"{len(confirmed)} confirmed subscription(s)")]
    return [(WARN, TOPIC, "no confirmed subscription: click the link in the confirmation email")]


def http(method, url, headers=None, timeout=15):
    req = urllib.request.Request(url, method=method, headers=headers or {})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read().decode()
            return r.status, {k.lower(): v for k, v in r.headers.items()}, (json.loads(raw) if raw else None)
    except urllib.error.HTTPError as e:
        raw = e.read().decode()
        try:
            body = json.loads(raw)
        except ValueError:
            body = raw
        return e.code, {k.lower(): v for k, v in e.headers.items()}, body
    except (urllib.error.URLError, TimeoutError) as e:
        return 0, {}, str(e)


def check_api(api_url, http_fn=http):
    base, out = api_url.rstrip("/"), []
    for uid in USERS:
        status, _, body = http_fn("GET", f"{base}/risk/{uid}")
        if status == 200 and isinstance(body, dict) and "level" in body:
            out.append((PASS, f"GET /risk/{uid}", f"{body.get('date')} level={body.get('level')} score={body.get('score')}"))
        else:
            out.append((FAIL, f"GET /risk/{uid}", f"status {status}: {str(body)[:120]}"))
    status, _, body = http_fn("GET", f"{base}/history/suresh_60?days=5")
    if status == 200 and isinstance(body, dict) and isinstance(body.get("days"), list):
        out.append((PASS, "GET /history", f"{len(body['days'])} day(s) returned"))
    elif status == 200 and isinstance(body, dict) and isinstance(body.get("history"), list):
        out.append((WARN, "GET /history", f"works ({len(body['history'])} day(s)), but the list is under 'history' and "
                                          "'days' is a number; the contract says 'days' is the list. "
                                          "Agree ONE shape with Arushi and Chetnenab, then update CONTRACT.md"))
    else:
        out.append((FAIL, "GET /history", f"status {status}: {str(body)[:120]}"))
    status, hdrs, _ = http_fn("OPTIONS", f"{base}/risk/suresh_60",
                              {"Origin": ORIGIN, "Access-Control-Request-Method": "GET"})
    allow = hdrs.get("access-control-allow-origin")
    if allow in ("*", ORIGIN):
        out.append((PASS, "CORS", f"allow-origin {allow}"))
    else:
        out.append((FAIL, "CORS", f"preflight status {status}, no allow-origin header: enable CORS on the HTTP API "
                                  "(the dashboard will be blocked otherwise)"))
    return out


# ------------------------------------------------------------------ runner
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--region", default=REGION)
    ap.add_argument("--api-url", default=os.environ.get("WINTER_API_URL"))
    ap.add_argument("--skip-api", action="store_true")
    args = ap.parse_args()

    try:
        import boto3
    except ImportError:
        print("boto3 not installed: activate the virtual environment (source .venv/bin/activate).")
        return 2

    results = check_identity(boto3.client("sts", region_name=args.region))
    if results[0][0] == FAIL:
        print_results(results)
        return 1

    ddb = boto3.resource("dynamodb", region_name=args.region)
    results += check_tables(ddb.Table)
    results += check_profile_fix(ddb.Table("winter-scores"))
    results += check_lambdas(boto3.client("lambda", region_name=args.region))
    results += check_sns(boto3.client("sns", region_name=args.region))
    if args.skip_api:
        results.append((SKIP, "api", "skipped (--skip-api)"))
    elif not args.api_url:
        results.append((SKIP, "api", "set WINTER_API_URL to check the live API"))
    else:
        results += check_api(args.api_url)

    return print_results(results)


def print_results(results):
    for status, name, detail in results:
        print(f"{status:<5} {name:<26} {detail}")
    counts = {s: sum(1 for r in results if r[0] == s) for s in (PASS, WARN, FAIL, SKIP)}
    print(f"\n{counts[PASS]} pass, {counts[WARN]} warn, {counts[FAIL]} fail, {counts[SKIP]} skipped")
    return 1 if counts[FAIL] else 0


if __name__ == "__main__":
    sys.exit(main())
