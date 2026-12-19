"""python tests/test_profiles.py"""
import os
import sys

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from personas import PERSONAS
from profiles import PROFILES
from scorer import vulnerability


def test_profiles_match_personas():
    assert {p.user_id: p.profile for p in PERSONAS} == PROFILES


def test_vulnerability_values():
    assert vulnerability(PROFILES["riya_25"]) == 1.0
    assert vulnerability(PROFILES["meera_52"]) == 1.0
    assert round(vulnerability(PROFILES["anil_45"]), 2) == 1.2
    assert round(vulnerability(PROFILES["suresh_60"]), 2) == 1.7


if __name__ == "__main__":
    for n, f in list(globals().items()):
        if n.startswith("test_"):
            f()
            print("PASS", n)
