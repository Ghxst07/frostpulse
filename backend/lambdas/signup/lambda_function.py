
import os
from datetime import datetime, timezone

import boto3
from botocore.exceptions import ClientError

from auth_utils import (
    parse_body,
    valid_user_id,
    hash_password,
    create_token,
    json_response
)


# ==================================================
# 1. CONFIGURATION
# ==================================================

dynamodb = boto3.resource("dynamodb")

users_table = dynamodb.Table(
    os.getenv("USERS_TABLE", "winter-users")
)

# Existing synthetic personas must be provisioned
# separately by the team.

RESERVED_USERS = {
    "riya_25",
    "suresh_60",
    "anil_45",
    "meera_52"
}


# ==================================================
# 2. SIGNUP HANDLER
# ==================================================

def lambda_handler(event, context):

    # Parse request

    try:
        body = parse_body(event)

    except ValueError as error:
        return json_response(
            400,
            {"message": str(error)}
        )

    user_id = body.get("user_id")
    name = body.get("name")
    age = body.get("age")
    password = body.get("password")


    # Validate username

    if not valid_user_id(user_id):
        return json_response(
            400,
            {
                "message": (
                    "Username must contain 3 to 50 "
                    "lowercase letters, numbers or underscores"
                )
            }
        )


    # Validate name

    if not isinstance(name, str):
        return json_response(
            400,
            {"message": "Please enter your name"}
        )

    name = name.strip()

    if not name or len(name) > 100:
        return json_response(
            400,
            {"message": "Please enter a valid name"}
        )


    # Validate age

    if type(age) is not int or not 18 <= age <= 120:
        return json_response(
            400,
            {"message": "Age must be between 18 and 120"}
        )


    # Protect existing demo persona IDs

    if user_id in RESERVED_USERS:
        return json_response(
            409,
            {
                "message": "That username is already taken"
            }
        )


    # Hash password

    try:
        password_hash = hash_password(password)

    except ValueError as error:
        return json_response(
            400,
            {"message": str(error)}
        )


    # Create account

    try:

        token = create_token(user_id)

        users_table.put_item(
            Item={
                "user_id": user_id,
                "name": name,
                "age": age,
                "password_hash": password_hash,
                "created_at": datetime.now(
                    timezone.utc
                ).isoformat()
            },
            ConditionExpression=(
                "attribute_not_exists(user_id)"
            )
        )

        return json_response(
            200,
            {
                "token": token,
                "user_id": user_id
            }
        )


    # Handle duplicate username

    except ClientError as error:

        error_code = error.response["Error"]["Code"]

        if error_code == "ConditionalCheckFailedException":

            return json_response(
                409,
                {
                    "message": "That username is already taken"
                }
            )

        print("Signup AWS error:", error_code)

        return json_response(
            500,
            {
                "message": "Unable to create account. Please try again."
            }
        )


    # Handle unexpected errors

    except Exception as error:

        print("Signup error:", type(error).__name__)

        return json_response(
            500,
            {
                "message": "Unable to create account. Please try again."
            }
        )
