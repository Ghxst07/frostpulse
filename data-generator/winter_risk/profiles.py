"""Demo user profiles for the scorer's vulnerability factor.

The scoring Lambda imports this (copy it into the Lambda zip with scorer.py and prompts.py).
Keep it a plain literal: no imports, so it works inside Lambda.
tests/test_profiles.py checks it matches personas.py, so the two cannot drift apart.
"""
PROFILES = {
    "riya_25":   {"age": 25, "hypertension": False, "smoker": False},
    "suresh_60": {"age": 60, "hypertension": True,  "smoker": False},
    "anil_45":   {"age": 45, "hypertension": False, "smoker": True},
    "meera_52":  {"age": 52, "hypertension": False, "smoker": False},
}
