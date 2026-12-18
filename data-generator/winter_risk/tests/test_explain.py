import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
import prompts


def _result():
    return {"status": "ok", "score": 12.1, "level": "High",
            "factors": [{"name": "Blood pressure", "contribution": 3.98,
                         "detail": "176 mmHg vs your usual 151"}],
            "env": {"tmean": 5.8, "tmin": -2.1, "pm25": 273.0, "temp_drop": 7.5},
            "baseline": {}, "vulnerability": 1.7}


class FakeClient:
    def __init__(self, text=None, boom=False):
        self.text, self.boom = text, boom
    def converse(self, **kw):
        if self.boom:
            raise RuntimeError("AccessDeniedException")
        return {"output": {"message": {"content": [
            {"reasoningContent": {"reasoningText": {"text": "thinking"}}},
            {"text": self.text}]}}}


def test_no_model_id_uses_template():
    os.environ.pop("BEDROCK_MODEL_ID", None)
    text, src = prompts.explain(_result(), "Suresh")
    assert src == "template" and "wellness information" in text


def test_bedrock_failure_falls_back():
    os.environ["BEDROCK_MODEL_ID"] = "x"
    text, src = prompts.explain(_result(), "Suresh", client=FakeClient(boom=True))
    assert src == "template" and text


def test_good_output_is_used_and_disclaimer_added():
    os.environ["BEDROCK_MODEL_ID"] = "x"
    ok = "Suresh, your blood pressure was 176 mmHg vs your usual 151. Consider taking it easy."
    text, src = prompts.explain(_result(), "Suresh", client=FakeClient(ok))
    assert src == "bedrock" and text.endswith(prompts.DISCLAIMER)


def test_invented_number_falls_back():
    os.environ["BEDROCK_MODEL_ID"] = "x"
    bad = "Suresh, your pressure was 190 mmHg. Consider resting."
    _, src = prompts.explain(_result(), "Suresh", client=FakeClient(bad))
    assert src == "template"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("PASS", name)