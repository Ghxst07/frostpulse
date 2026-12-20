
import os
import sys
import json
import importlib.util
from pathlib import Path
from datetime import datetime, timedelta, timezone

import boto3
import pytest
import jwt
import bcrypt

from moto import mock_aws


ROOT = Path(__file__).resolve().parents[2]
SHARED = ROOT / "backend" / "shared"

sys.path.insert(0, str(SHARED))

import auth_utils


# ==================================================
# TEST ENVIRONMENT
# ==================================================

def load_lambda(name):

    path = (
        ROOT / "backend" / "lambdas"
        / name / "lambda_function.py"
    )

    spec = importlib.util.spec_from_file_location(
        f"test_{name}_lambda",
        path
    )

    module = importlib.util.module_from_spec(spec)

    spec.loader.exec_module(module)

    return module


@pytest.fixture
def auth_environment(monkeypatch):

    monkeypatch.setenv("AWS_ACCESS_KEY_ID", "testing")
    monkeypatch.setenv("AWS_SECRET_ACCESS_KEY", "testing")
    monkeypatch.setenv("AWS_SESSION_TOKEN", "testing")
    monkeypatch.setenv("AWS_DEFAULT_REGION", "ap-south-1")
    monkeypatch.setenv("USERS_TABLE", "winter-users")

    auth_utils.get_jwt_secret.cache_clear()

    with mock_aws():

        dynamodb = boto3.resource(
            "dynamodb",
            region_name="ap-south-1"
        )

        table = dynamodb.create_table(
            TableName="winter-users",
            KeySchema=[
                {
                    "AttributeName": "user_id",
                    "KeyType": "HASH"
                }
            ],
            AttributeDefinitions=[
                {
                    "AttributeName": "user_id",
                    "AttributeType": "S"
                }
            ],
            BillingMode="PAY_PER_REQUEST"
        )

        secrets = boto3.client(
            "secretsmanager",
            region_name="ap-south-1"
        )

        secrets.create_secret(
            Name=auth_utils.JWT_SECRET_ID,
            SecretString="mock-test-secret-" * 5
        )

        signup = load_lambda("signup")
        login = load_lambda("login")

        yield signup, login, table

    auth_utils.get_jwt_secret.cache_clear()


# ==================================================
# HELPERS
# ==================================================

def request(body):

    return {
        "body": json.dumps(body),
        "headers": {
            "Content-Type": "application/json"
        }
    }


def sample_user():

    return {
        "user_id": "testuser_25",
        "name": "Test User",
        "age": 25,
        "password": "TestPassword123!"
    }


# ==================================================
# 1. SUCCESSFUL SIGNUP
# ==================================================

def test_signup_success(auth_environment):

    signup, login, table = auth_environment

    response = signup.lambda_handler(
        request(sample_user()), None
    )

    assert response["statusCode"] == 200

    body = json.loads(response["body"])

    assert body["user_id"] == "testuser_25"
    assert "token" in body

    payload = auth_utils.verify_token(body["token"])

    assert payload["user_id"] == "testuser_25"


# ==================================================
# 2. PASSWORD IS NOT STORED AS PLAINTEXT
# ==================================================

def test_password_hash(auth_environment):

    signup, login, table = auth_environment

    user = sample_user()

    signup.lambda_handler(request(user), None)

    item = table.get_item(
        Key={"user_id": user["user_id"]}
    )["Item"]

    assert "password" not in item

    assert item["password_hash"] != user["password"]

    assert bcrypt.checkpw(
        user["password"].encode(),
        item["password_hash"].encode()
    )


# ==================================================
# 3. DUPLICATE USERNAME
# ==================================================

def test_duplicate_signup(auth_environment):

    signup, login, table = auth_environment

    signup.lambda_handler(request(sample_user()), None)

    response = signup.lambda_handler(
        request(sample_user()), None
    )

    assert response["statusCode"] == 409

    assert json.loads(response["body"])["message"] == (
        "That username is already taken"
    )


# ==================================================
# 4. SUCCESSFUL LOGIN
# ==================================================

def test_login_success(auth_environment):

    signup, login, table = auth_environment

    signup.lambda_handler(request(sample_user()), None)

    response = login.lambda_handler(
        request({
            "user_id": "testuser_25",
            "password": "TestPassword123!"
        }),
        None
    )

    assert response["statusCode"] == 200

    body = json.loads(response["body"])

    assert body["user_id"] == "testuser_25"

    assert auth_utils.verify_token(body["token"])


# ==================================================
# 5. WRONG PASSWORD
# ==================================================

def test_wrong_password(auth_environment):

    signup, login, table = auth_environment

    signup.lambda_handler(request(sample_user()), None)

    response = login.lambda_handler(
        request({
            "user_id": "testuser_25",
            "password": "IncorrectPassword"
        }),
        None
    )

    assert response["statusCode"] == 401

    assert json.loads(response["body"])["message"] == (
        "Wrong username or password"
    )


# ==================================================
# 6. UNKNOWN USER
# ==================================================

def test_unknown_user(auth_environment):

    signup, login, table = auth_environment

    response = login.lambda_handler(
        request({
            "user_id": "unknown_25",
            "password": "TestPassword123!"
        }),
        None
    )

    assert response["statusCode"] == 401


# ==================================================
# 7. INVALID SIGNUP INPUT
# ==================================================

def test_invalid_signup(auth_environment):

    signup, login, table = auth_environment

    user = sample_user()
    user["password"] = "123"

    response = signup.lambda_handler(
        request(user), None
    )

    assert response["statusCode"] == 400


# ==================================================
# 8. RESERVED DEMO USER
# ==================================================

def test_reserved_user(auth_environment):

    signup, login, table = auth_environment

    user = sample_user()
    user["user_id"] = "riya_25"

    response = signup.lambda_handler(
        request(user), None
    )

    assert response["statusCode"] == 409


# ==================================================
# 9. INVALID JWT
# ==================================================

def test_invalid_token(auth_environment):

    assert auth_utils.verify_token(
        "invalid-token"
    ) is None


# ==================================================
# 10. EXPIRED JWT
# ==================================================

def test_expired_token(auth_environment):

    now = datetime.now(timezone.utc)

    token = jwt.encode(
        {
            "sub": "testuser_25",
            "user_id": "testuser_25",
            "iat": now - timedelta(hours=25),
            "exp": now - timedelta(hours=1),
            "iss": auth_utils.JWT_ISSUER,
            "aud": auth_utils.JWT_AUDIENCE
        },
        auth_utils.get_jwt_secret(),
        algorithm="HS256"
    )

    assert auth_utils.verify_token(token) is None


# ==================================================
# 11. MISSING AUTHORIZATION HEADER
# ==================================================

def test_missing_token(auth_environment):

    assert auth_utils.authenticate_request({}) is None


# ==================================================
# 12. VALID BEARER TOKEN
# ==================================================

def test_valid_bearer_token(auth_environment):

    token = auth_utils.create_token("testuser_25")

    event = {
        "headers": {
            "Authorization": f"Bearer {token}"
        }
    }

    payload = auth_utils.authenticate_request(event)

    assert payload["user_id"] == "testuser_25"
