import sys
import json

from pathlib import Path
from datetime import date, timedelta

ROOT = Path(__file__).resolve().parents[1]

sys.path.insert(
    0,
    str(ROOT / "backend/lambdas/score")
)

from lambda_function import lambda_handler


USERS = [
    "riya_25",
    "suresh_60",
    "anil_45",
    "meera_52"
]


def main():

    start = date(2026, 11, 1)

    for i in range(45):

        current_date = (
            start + timedelta(days=i)
        ).isoformat()

        for user_id in USERS:

            result = lambda_handler(
                {
                    "user_id": user_id,
                    "date": current_date,
                    "notify": False
                },
                None
            )

            print(
                json.loads(result["body"])
            )

    print("Historical scoring complete.")


if __name__ == "__main__":
    main()