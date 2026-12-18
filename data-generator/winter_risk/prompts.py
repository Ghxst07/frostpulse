"""Text for the morning nudge.

  template_explanation()  - deterministic fallback, no AWS needed (use it if Bedrock is down)
  build_bedrock_prompt()  - grounded prompt: the model may only use numbers we give it
"""

SYSTEM_PROMPT = (
    "You write short wellness nudges for a winter-health awareness app. "
    "Rules: use ONLY the numbers in the data provided, never invent or estimate numbers. "
    "Do not diagnose, name diseases, or give medical instructions. "
    "Use soft language such as 'consider' or 'you may want to'. "
    "Maximum 3 sentences, plain everyday English, no bullet points."
)


def _top_factors(result: dict, k: int = 2):
    return [f for f in result["factors"][:k] if f["contribution"] >= 0.3]


def build_bedrock_prompt(result: dict, first_name: str) -> str:
    lines = [f"- {f['name']}: {f['detail']} (adds {f['contribution']} to the score)"
             for f in result["factors"][:4]]
    env = result["env"]
    return (
        f"Person: {first_name}\n"
        f"Today's winter strain level: {result['level']} (score {result['score']})\n"
        f"Weather: average {env['tmean']} C, overnight low {env['tmin']} C, "
        f"PM2.5 {env['pm25']:.0f} ug/m3\n"
        "Main contributors:\n" + "\n".join(lines) + "\n\n"
        "Write the morning nudge. End with the exact words: "
        "'This is wellness information, not medical advice.'"
    )


def template_explanation(result: dict, first_name: str) -> str:
    if result["status"] != "ok":
        return (f"{first_name}, we are still learning your normal pattern "
                f"({result['days_of_history']} of {result['days_needed']} days so far). "
                "This is wellness information, not medical advice.")

    top = _top_factors(result)
    if result["level"] == "Normal" or not top:
        return (f"{first_name}, your readings look close to your usual pattern today. "
                "This is wellness information, not medical advice.")
    nice = lambda n: n if n.isupper() or n[1:2].isupper() else n[0].lower() + n[1:]   # keep "HRV", "PM2.5"
    why = "; ".join(f"{nice(f['name'])} ({f['detail']})" for f in top)
    action = ("limit early-morning outdoor exertion and keep warm"
              if result["level"] == "High" else "take it easy outdoors this morning")
    return (f"{first_name}, your winter strain level is {result['level'].lower()} today, "
            f"mainly because of {why}. You may want to {action}. "
            "This is wellness information, not medical advice.")

import os
import re

DISCLAIMER = "This is wellness information, not medical advice."
_NUM = re.compile(r"\d+(?:\.\d+)?")


def _call_bedrock(prompt: str, model_id: str, client=None) -> str:
    """Call Bedrock via the Converse API and return the text only."""
    if client is None:
        import boto3
        from botocore.config import Config
        client = boto3.client(
            "bedrock-runtime",
            region_name=os.environ.get("AWS_REGION", "ap-south-1"),
            config=Config(connect_timeout=5, read_timeout=20,
                          retries={"max_attempts": 1}),
        )
    resp = client.converse(
        modelId=model_id,
        system=[{"text": SYSTEM_PROMPT}],
        messages=[{"role": "user", "content": [{"text": prompt}]}],
        inferenceConfig={"maxTokens": 512, "temperature": 0.3},
    )
    blocks = resp["output"]["message"]["content"]
    # reasoning models may return reasoning blocks first: keep text blocks only
    return " ".join(b["text"] for b in blocks if "text" in b).strip()


def _numbers_ok(text: str, prompt: str) -> bool:
    """Reject output that contains a number not present in the prompt."""
    allowed = set(_NUM.findall(prompt))
    return all(n in allowed for n in _NUM.findall(text))


def explain(result: dict, first_name: str, client=None):
    """Return (explanation, source). source is 'bedrock' or 'template'.
    Never raises: any problem falls back to the template."""
    fallback = template_explanation(result, first_name)
    model_id = os.environ.get("BEDROCK_MODEL_ID", "").strip()
    if not model_id or result.get("status") != "ok":
        return fallback, "template"
    try:
        prompt = build_bedrock_prompt(result, first_name)
        text = _call_bedrock(prompt, model_id, client=client)
        if not text or not _numbers_ok(text, prompt):
            return fallback, "template"
        if DISCLAIMER not in text:
            text = f"{text} {DISCLAIMER}"
        return text, "bedrock"
    except Exception as e:  # noqa: BLE001 (deliberate: never break scoring)
        print(f"bedrock failed, using template: {type(e).__name__}: {e}")
        return fallback, "template"