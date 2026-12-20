
import os
import json
import base64
import re
from datetime import datetime, timedelta, timezone
from functools import lru_cache

import boto3
import bcrypt
import jwt


# ==================================================
# 1. CONFIGURATION
# ==================================================

AWS_REGION = os.getenv("AWS_REGION", "ap-south-1")

JWT_SECRET_ID = os.getenv(
    "JWT_SECRET_ID",
    "frostpulse/jwt-secret"
)

JWT_ALGORITHM = "HS256"
JWT_EXPIRY_HOURS = 24
JWT_ISSUER = "frostpulse"
JWT_AUDIENCE = "frostpulse-api"


# ==================================================
# 2. RETRIEVE JWT SECRET
# ==================================================

@lru_cache(maxsize=1)
def get_jwt_secret():

    client = boto3.client(
        "secretsmanager",
        region_name=AWS_REGION
    )

    response = client.get_secret_value(
        SecretId=JWT_SECRET_ID
    )

    secret = response["SecretString"]

    if len(secret.encode("utf-8")) < 32:
        raise RuntimeError("JWT secret is too short")

    return secret


# ==================================================
# 3. PASSWORD HASHING
# ==================================================

def hash_password(password):

    if not isinstance(password, str):
        raise ValueError("Password must be text")

    if len(password) < 8:
        raise ValueError(
            "Password must contain at least 8 characters"
        )

    password_bytes = password.encode("utf-8")

    if len(password_bytes) > 72:
        raise ValueError("Password is too long")

    salt = bcrypt.gensalt(rounds=12)

    hashed = bcrypt.hashpw(
        password_bytes,
        salt
    )

    return hashed.decode("utf-8")


# ==================================================
# 4. PASSWORD VERIFICATION
# ==================================================

def verify_password(password, password_hash):

    if not isinstance(password, str):
        return False

    if not isinstance(password_hash, str):
        return False

    try:

        password_bytes = password.encode("utf-8")

        if len(password_bytes) > 72:
            return False

        return bcrypt.checkpw(
            password_bytes,
            password_hash.encode("utf-8")
        )

    except (ValueError, TypeError):

        return False


# ==================================================
# 5. CREATE JWT TOKEN
# ==================================================

def create_token(user_id):

    now = datetime.now(timezone.utc)

    payload = {
        "sub": user_id,
        "user_id": user_id,
        "iat": now,
        "exp": now + timedelta(
            hours=JWT_EXPIRY_HOURS
        ),
        "iss": JWT_ISSUER,
        "aud": JWT_AUDIENCE
    }

    token = jwt.encode(
        payload,
        get_jwt_secret(),
        algorithm=JWT_ALGORITHM
    )

    return token


# ==================================================
# 6. VERIFY JWT TOKEN
# ==================================================

def verify_token(token):

    try:

        payload = jwt.decode(
            token,
            get_jwt_secret(),
            algorithms=[JWT_ALGORITHM],
            issuer=JWT_ISSUER,
            audience=JWT_AUDIENCE,
            options={
                "require": [
                    "sub",
                    "user_id",
                    "iat",
                    "exp",
                    "iss",
                    "aud"
                ]
            }
        )

        user_id = payload["user_id"]

        if not valid_user_id(user_id):
            return None

        if payload["sub"] != user_id:
            return None

        return payload

    except jwt.InvalidTokenError:

        return None


# ==================================================
# 7. EXTRACT AUTHORIZATION HEADER
# ==================================================

def authenticate_request(event):

    headers = event.get("headers") or {}

    headers = {
        str(key).lower(): value
        for key, value in headers.items()
    }

    authorization = headers.get("authorization", "")

    if not isinstance(authorization, str):
        return None

    parts = authorization.split()

    if len(parts) != 2:
        return None

    if parts[0].lower() != "bearer":
        return None

    token = parts[1]

    return verify_token(token)


# ==================================================
# 8. VALIDATE USER ID
# ==================================================

def valid_user_id(user_id):

    if not isinstance(user_id, str):
        return False

    return bool(
        re.fullmatch(
            r"[a-z0-9_]{3,50}",
            user_id
        )
    )


# ==================================================
# 9. PARSE REQUEST BODY
# ==================================================

def parse_body(event):

    body = event.get("body")

    if body is None:
        raise ValueError("Request body is required")

    try:

        if event.get("isBase64Encoded"):
            body = base64.b64decode(
                body,
                validate=True
            ).decode("utf-8")

        if isinstance(body, str):
            body = json.loads(body)

    except (ValueError, TypeError, UnicodeError):

        raise ValueError("Invalid JSON request")

    if not isinstance(body, dict):
        raise ValueError("Invalid request body")

    return body


# ==================================================
# 10. STANDARD API RESPONSE
# ==================================================

def json_response(status_code, data):

    return {
        "statusCode": status_code,
        "headers": {
            "Content-Type": "application/json",
            "Cache-Control": "no-store"
        },
        "body": json.dumps(data)
    }
