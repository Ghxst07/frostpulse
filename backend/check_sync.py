"""Check that copies of scorer.py, prompts.py and profiles.py inside Lambda folders match the
canonical files in data-generator/winter_risk/. Run it before every Lambda deploy.

    python backend/check_sync.py            # report (exit code 1 if any copy differs)
    python backend/check_sync.py --fix      # overwrite the copies with the canonical files
"""
import argparse
import difflib
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CANON_DIR = ROOT / "data-generator" / "winter_risk"
NAMES = ("scorer.py", "prompts.py", "profiles.py")
SKIP = {".git", ".venv", "venv", "node_modules", "__pycache__", "out", "dist", "build"}


def normalize(text: str):
    return [line.rstrip() for line in text.replace("\r\n", "\n").split("\n")]


def find_copies(root: Path, canon_dir: Path):
    found = []
    for name in NAMES:
        for p in root.rglob(name):
            if any(part in SKIP for part in p.relative_to(root).parts):
                continue
            if p.resolve() == (canon_dir / name).resolve():
                continue
            found.append((name, p))
    return sorted(found, key=lambda x: str(x[1]))


def compare(canon_dir: Path, name: str, copy: Path):
    a = normalize((canon_dir / name).read_text())
    b = normalize(copy.read_text())
    if a == b:
        return None
    return "\n".join(difflib.unified_diff(a, b, "canonical/" + name, str(copy), lineterm="", n=1))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--fix", action="store_true")
    args = ap.parse_args()

    missing = [n for n in NAMES if not (CANON_DIR / n).exists()]
    if missing:
        print(f"Canonical file(s) missing in {CANON_DIR}: {missing}")
        return 2

    copies = find_copies(ROOT, CANON_DIR)
    if not copies:
        print("No copies found outside data-generator/. Is the Lambda code in this repo?")
        return 0

    bad = 0
    for name, path in copies:
        diff = compare(CANON_DIR, name, path)
        rel = path.relative_to(ROOT)
        if diff is None:
            print(f"OK    {rel}")
            continue
        bad += 1
        print(f"DIFF  {rel}")
        print("\n".join(diff.split("\n")[:25]))
        if args.fix:
            shutil.copyfile(CANON_DIR / name, path)
            print(f"      -> overwritten with canonical {name}")

    if bad and not args.fix:
        print(f"\n{bad} copy(ies) differ. Review the diff, then run with --fix if the canonical file is right.")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
