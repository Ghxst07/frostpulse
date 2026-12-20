"""python backend/tests/test_prototype_check.py"""
import json
import sys
import threading
from decimal import Decimal
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import prototype_check as pc


class FakeTable:
    def __init__(self, items=None, error=None, single=None):
        self.items, self.error, self.single = items or [], error, single or {}

    def scan(self, **kw):
        if self.error:
            raise self.error
        return {"Items": self.items}

    def get_item(self, Key):
        return {"Item": self.single[(Key["user_id"], Key["date"])]} if (Key["user_id"], Key["date"]) in self.single else {}


class AwsError(Exception):
    def __init__(self, code):
        self.response = {"Error": {"Code": code}}


def _rows(users, n, extra=None):
    return [dict({"user_id": u, "date": f"d{i}"}, **(extra or {})) for u in users for i in range(n)]


def statuses(results):
    return {name: st for st, name, _ in results}


def test_tables_pass_and_failures():
    good = {
        "winter-readings": FakeTable(_rows(pc.USERS, 45)),
        "winter-scores": FakeTable(_rows(pc.USERS, 45)),
        "winter-weather": FakeTable([{"location": "lucknow", "date": f"d{i}"} for i in range(45)]),
    }
    assert set(statuses(pc.check_tables(good.__getitem__)).values()) == {pc.PASS}

    bad = dict(good)
    bad["winter-weather"] = FakeTable([{"location": "Lucknow", "date": f"d{i}"} for i in range(45)])  # capital L
    bad["winter-scores"] = FakeTable(error=AwsError("ResourceNotFoundException"))
    bad["winter-readings"] = FakeTable(_rows(pc.USERS, 40))
    st = statuses(pc.check_tables(bad.__getitem__))
    assert st["winter-weather"] == pc.FAIL and st["winter-scores"] == pc.FAIL and st["winter-readings"] == pc.WARN


def test_profile_check_catches_missing_profile():
    ok = FakeTable(single={("suresh_60", "2026-12-01"): {"vulnerability": Decimal("1.7")},
                           ("anil_45", "2026-12-01"): {"vulnerability": Decimal("1.2")}})
    assert set(statuses(pc.check_profile_fix(ok)).values()) == {pc.PASS}
    buggy = FakeTable(single={("suresh_60", "2026-12-01"): {"vulnerability": Decimal("1.0")},
                              ("anil_45", "2026-12-01"): {"vulnerability": Decimal("1.0")}})
    res = pc.check_profile_fix(buggy)
    assert set(statuses(res).values()) == {pc.FAIL} and all("without the user profile" in item[2] for item in res)


class FakeLambda:
    def __init__(self, existing):
        self.existing = existing

    def get_function_configuration(self, FunctionName):
        if FunctionName not in self.existing:
            raise AwsError("ResourceNotFoundException")
        return self.existing[FunctionName]


def test_lambda_check():
    cfg = {"Runtime": "python3.12", "Timeout": 60, "MemorySize": 512,
           "Role": "arn:aws:iam::1:role/winter-lambda-role", "Layers": [{"Arn": "x"}]}
    lam = FakeLambda({"winter-ingest": cfg, "winter-score": dict(cfg, Timeout=3, Layers=[])})
    st = statuses(pc.check_lambdas(lam))
    assert st["winter-ingest"] == pc.PASS and st["winter-score"] == pc.WARN
    assert st["winter-weather"] == pc.FAIL and st["winter-api"] == pc.FAIL


class FakeSns:
    def __init__(self, subs, topic=True):
        self.subs, self.topic = subs, topic

    def list_topics(self):
        return {"Topics": [{"TopicArn": "arn:aws:sns:ap-south-1:1:winter-alerts"}] if self.topic else []}

    def list_subscriptions_by_topic(self, TopicArn):
        return {"Subscriptions": [{"SubscriptionArn": s} for s in self.subs]}


def test_sns_check():
    assert pc.check_sns(FakeSns(["arn:aws:sns:x:1:winter-alerts:abc"]))[0][0] == pc.PASS
    assert pc.check_sns(FakeSns(["PendingConfirmation"]))[0][0] == pc.WARN
    assert pc.check_sns(FakeSns([], topic=False))[0][0] == pc.FAIL


def test_identity_check():
    class Bad:
        def get_caller_identity(self):
            raise AwsError("ExpiredToken")
    assert pc.check_identity(Bad())[0][0] == pc.FAIL

    class Good:
        def get_caller_identity(self):
            return {"Arn": "arn:aws:iam::1:user/x"}
    assert pc.check_identity(Good())[0][0] == pc.PASS


def _make_server(cors=True, broken=()):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def _send(self, code, body=None, extra=None):
            data = json.dumps(body).encode() if body is not None else b""
            self.send_response(code)
            self.send_header("content-type", "application/json")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(data)

        def do_OPTIONS(self):
            self._send(204, None, {"access-control-allow-origin": "*"} if cors else {})

        def do_GET(self):
            if any(b in self.path for b in broken):
                return self._send(500, {"error": "boom"})
            if self.path.startswith("/risk/"):
                return self._send(200, {"date": "2026-12-15", "level": "Normal", "score": 1.2})
            if self.path.startswith("/history/"):
                return self._send(200, {"user_id": "suresh_60", "days": [{}, {}]})
            self._send(404, {"error": "no"})

    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


def test_api_check_pass_cors_missing_and_broken_route():
    srv = _make_server()
    try:
        res = pc.check_api(f"http://127.0.0.1:{srv.server_port}")
        assert set(statuses(res).values()) == {pc.PASS}
    finally:
        srv.shutdown()

    srv = _make_server(cors=False, broken=("meera_52",))
    try:
        st = statuses(pc.check_api(f"http://127.0.0.1:{srv.server_port}"))
        assert st["CORS"] == pc.FAIL and st["GET /risk/meera_52"] == pc.FAIL and st["GET /risk/riya_25"] == pc.PASS
    finally:
        srv.shutdown()


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_") and callable(fn):
            fn()
            print("PASS", name)
