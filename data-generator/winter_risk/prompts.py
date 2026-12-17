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
<<<<<<< HEAD
    if result["status"] != "ok":
        return (f"{first_name}, we are still learning your normal pattern "
                f"({result['days_of_history']} of {result['days_needed']} days so far).")
=======
        if result["status"] != "ok":
            return (f"{first_name}, we are still learning your normal pattern "
                f"({result['days_of_history']} of {result['days_needed']} days so far). "
                "This is wellness information, not medical advice.")

>>>>>>> 6e568bdab00c2f69a81f1dd1f80c84ca4f955f5d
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
