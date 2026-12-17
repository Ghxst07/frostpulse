
import boto3
from botocore.exceptions import BotoCoreError, ClientError

REGION = "ap-south-1"

REQUIRED_TABLES = [
    "winter-readings",
    "winter-weather",
    "winter-scores"
]


def check_aws():

    try:
        session = boto3.Session(region_name=REGION)

        sts = session.client("sts")
        identity = sts.get_caller_identity()

        print("\nAWS CONNECTION SUCCESSFUL")
        print("Account:", identity["Account"])
        print("Region:", session.region_name)

        dynamodb = session.client("dynamodb")

        print("\nChecking DynamoDB tables...\n")

        all_ready = True

        for table_name in REQUIRED_TABLES:

            try:
                response = dynamodb.describe_table(
                    TableName=table_name
                )

                table = response["Table"]

                print(f"[FOUND] {table_name}")
                print("Status:", table["TableStatus"])
                print("Keys:", table["KeySchema"])
                print()

                if table["TableStatus"] != "ACTIVE":
                    all_ready = False

            except ClientError as error:

                all_ready = False

                print(f"[UNAVAILABLE] {table_name}")
                print(error.response["Error"]["Code"])

        if all_ready:
            print("All required tables are ready.")
        else:
            print("Some database prerequisites are pending.")

        return all_ready

    except (BotoCoreError, ClientError) as error:

        print("AWS CONNECTION FAILED")
        print(str(error))

        return False


if __name__ == "__main__":
    raise SystemExit(0 if check_aws() else 1)
