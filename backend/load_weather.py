import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(
    0,
    str(ROOT / "backend/lambdas/weather")
)

from lambda_function import lambda_handler


if __name__ == "__main__":
    result = lambda_handler(
        {
            "mode": "demo",
            "start": "2026-11-01",
            "days": 45,
            "seed": 1
        },
        None
    )

    print(result)