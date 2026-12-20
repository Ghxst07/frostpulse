
import os

import boto3
import bcrypt
from botocore.exceptions import ClientError

from auth_utils import (
    parse_body,
    valid_user_id,
    verify_password,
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

INVALID_CREDENTIALS = {
    "message": "Wrong username or password"
}

# Dummy hash reduces timing differences between
# existing and nonexistent usernames.

DUMMY_HASH = bcrypt.hashpw(
    b"dummy-password-not-for-login",
    bcrypt.gensalt(rounds=12)
).decode("utf-8")


# ==================================================
# 2. LOGIN HANDLER
# ==================================================

def lambda_handler(event, context):

    # Parse request body

    try:
        body = parse_body(event)

    except ValueError as error:
        return json_response(
            400,
            {"message": str(error)}
        )

    user_id = body.get("user_id")
    password = body.get("password")


    # Validate credentials

    if not valid_user_id(user_id):
        return json_response(
            401,
            INVALID_CREDENTIALS
        )

    if not isinstance(password, str):
        return json_response(
            401,
            INVALID_CREDENTIALS
        )

    if not password or len(password.encode("utf-8")) > 72:
        return json_response(
            401,
            INVALID_CREDENTIALS
        )


    # Retrieve user from DynamoDB

    try:

        response = users_table.get_item(
            Key={
                "user_id": user_id
            },
            ConsistentRead=True
        )

        user = response.get("Item")

        password_hash = (
            user.get("password_hash", DUMMY_HASH)
            if user
            else DUMMY_HASH
        )


        # Verify password

        password_valid = verify_password(
            password,
            password_hash
        )

        if not user or not password_valid:
            return json_response(
                401,
                INVALID_CREDENTIALS
            )


        # Generate JWT

        token = create_token(user_id)

        return json_response(
            200,
            {
                "token": token,
                "user_id": user_id
            }
        )


    # Handle AWS errors

    except ClientError as error:

        print(
            "Login AWS error:",
            error.response["Error"]["Code"]
        )

        return json_response(
            500,
            {
                "message": "Unable to log in. Please try again."
            }
        )


    # Handle unexpected errors

    except Exception as error:

        print(
            "Login error:",
            type(error).__name__
        )

        return json_response(
            500,
            {
                "message": "Unable to log in. Please try again."
            }
        )
