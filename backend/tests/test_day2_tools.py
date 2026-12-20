"""Offline tests for the Day 2 tools. Run from the repo root:  python backend/tests/test_day2_tools.py"""
import json
import sys
import tempfile
import threading
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

BACKEND = Path(__file__).resolve().parents[1]
ROOT = BACKEND.parent
sys.path.insert(0, str(BACKEND))
sys.path.insert(0, str(ROOT / "data-generator" / "winter_risk"))

import check_sync
import compare_weather
import explain_day
import export_scores
import roundtrip_test
import upload_readings
from weather import demo_cold_snap


# ---------- export_scores ----------
def test_to_native_converts_decimals():
    out = export_scores.to_native({"a": Decimal("4.0"), "b": [Decimal("2.5")], "c": {"d": Decimal("7")}})
    assert out == {"a": 4, "b": [2.5], "c": {"d": 7}}
    json.dumps(out)   # must be JSON-serialisable


def test_group_timelines_sorts_and_normalises_calibrating():
    raw = [
        {"user_id": "u", "date": "2026-11-09", "status": "ok", "score": Decimal("1.5"), "level": "Normal"},
        {"user_id": "u", "date": "2026-11-02", "status": "calibrating", "days_of_history": Decimal("1")},
        {"user_id": "a", "date": "2026-11-01", "status": "ok", "score": Decimal("3"), "level": "Elevated"},
    ]
    t = export_scores.group_timelines(raw)
    assert list(t) == ["a", "u"]                     # users sorted
    assert [d["date"] for d in t["u"]] == ["2026-11-02", "2026-11-09"]
    cal = t["u"][0]
    assert cal["score"] is None and cal["level"] == "Calibrating" and cal["factors"] == []
    assert "user_id" not in cal


# ---------- compare_weather ----------
def _db_rows(df, tweak=None):
    rows = [{"location": "lucknow", "date": str(r.date.date()), "tmean": Decimal(str(r.tmean)),
             "tmin": Decimal(str(r.tmin)), "pm25": Decimal(str(r.pm25))} for r in df.itertuples(index=False)]
    if tweak:
        tweak(rows)
    return rows


def test_compare_weather_detects_match_and_differences():
    df = demo_cold_snap()
    problems, n = compare_weather.compare(_db_rows(df), df)
    assert problems == [] and n == len(df)

    def tweak(rows):
        rows[3]["tmean"] = Decimal("99")
        del rows[5]
    problems, _ = compare_weather.compare(_db_rows(df, tweak), df)
    assert any("tmean" in p for p in problems) and any("missing" in p for p in problems)


# ---------- explain_day ----------
def test_format_day_splits_body_and_weather():
    item = {"date": "2026-11-29", "score": Decimal("12.1"), "level": "High", "vulnerability": Decimal("1.7"),
            "env": {"tmean": Decimal("5.8"), "tmin": Decimal("-2"), "temp_drop": Decimal("7.5"), "pm25": Decimal("273")},
            "baseline": {"resting_hr": Decimal("78")},
            "factors": [{"name": "Blood pressure", "contribution": Decimal("4"), "detail": "x"},
                        {"name": "Cold", "contribution": Decimal("1.5"), "detail": "y"}]}
    text = explain_day.format_day(item)
    assert "body signals total 4.00" in text and "weather terms total 1.50" in text


# ---------- check_sync ----------
def test_check_sync_finds_and_compares_copies():
    with tempfile.TemporaryDirectory() as d:
        root = Path(d)
        canon = root / "data-generator" / "winter_risk"
        canon.mkdir(parents=True)
        for n in check_sync.NAMES:
            (canon / n).write_text("x = 1\n")
        lam = root / "backend" / "lambdas" / "score"
        lam.mkdir(parents=True)
        (lam / "scorer.py").write_bytes(b"x = 1  \r\n")       # same after normalising whitespace/CRLF
        (lam / "prompts.py").write_text("x = 2\n")           # different
        (root / ".venv").mkdir()
        (root / ".venv" / "scorer.py").write_text("ignored")  # must be skipped
        copies = check_sync.find_copies(root, canon)
        assert [c[0] for c in copies] == ["prompts.py", "scorer.py"]
        assert check_sync.compare(canon, "scorer.py", lam / "scorer.py") is None
        assert "x = 2" in check_sync.compare(canon, "prompts.py", lam / "prompts.py")


# ---------- upload_readings (local mock server) ----------
class _Handler(BaseHTTPRequestHandler):
    calls = {"n": 0}

    def log_message(self, *a):
        pass

    def do_POST(self):
        length = int(self.headers.get("content-length", 0))
        body = json.loads(self.rfile.read(length))
        _Handler.calls["n"] += 1
        if self.headers.get("x-api-key") != "secret":
            code, out = 401, {"error": "unauthorized"}
        elif body["user_id"] == "throttle_once" and _Handler.calls["n"] == 1:
            code, out = 429, {"error": "slow down"}
        else:
            code, out = 200, {"ok": True, "user_id": body["user_id"], "date": body["timestamp"][:10]}
        data = json.dumps(out).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.end_headers()
        self.wfile.write(data)


def test_post_reading_key_and_retry():
    srv = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    p = {"user_id": "suresh_60", "timestamp": "2026-11-29T07:00:00"}
    try:
        assert upload_readings.post_reading(url, p, key="secret")[0] == 200
        assert upload_readings.post_reading(url, p, key="wrong")[0] == 401
        assert upload_readings.post_reading(url, p, key=None)[0] == 401
        _Handler.calls["n"] = 0
        waits = []
        t = {"user_id": "throttle_once", "timestamp": "2026-11-29T07:00:00"}
        assert upload_readings.post_reading(url, t, key="secret", sleep=waits.append)[0] == 200
        assert waits == [1.0]                              # one retry after a 429
    finally:
        srv.shutdown()


# ---------- roundtrip_test ----------
def _fakes(risk, post_status=200, fn_error=None):
    return (lambda p: (post_status, {"ok": True}),
            lambda ev: (200, fn_error, {"done": True}, ""),
            lambda uid: (200, risk))


def test_roundtrip_pass_and_failures():
    good = {"date": "2026-12-15", "status": "ok", "score": 9.5, "level": "High", "explanation": "e", "factors": []}
    tpl = '{"user_id": "{user_id}", "date": "{date}"}'
    ok, _ = roundtrip_test.run_roundtrip(*_fakes(good), "suresh_60", "2026-12-15", tpl)
    assert ok
    ok, msgs = roundtrip_test.run_roundtrip(*_fakes(good, post_status=401), "suresh_60", "2026-12-15", tpl)
    assert not ok and "ingest failed" in msgs[-1]
    ok, msgs = roundtrip_test.run_roundtrip(*_fakes(good, fn_error="Unhandled"), "suresh_60", "2026-12-15", tpl)
    assert not ok and "scoring failed" in msgs[-1]
    stale = dict(good, date="2026-12-14")
    ok, msgs = roundtrip_test.run_roundtrip(*_fakes(stale), "suresh_60", "2026-12-15", tpl)
    assert not ok and "not 2026-12-15" in msgs[-1]
    low = dict(good, score=1.0, level="Normal")
    ok, _ = roundtrip_test.run_roundtrip(*_fakes(low), "suresh_60", "2026-12-15", tpl)
    assert not ok


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("PASS", name)
