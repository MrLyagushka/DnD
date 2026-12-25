"""Tests for Telegram initData validation."""

import hashlib
import hmac
import json
import time
from urllib.parse import urlencode

import pytest

from app.api.auth import AuthError, validate_init_data

BOT_TOKEN = "123456:TEST_TOKEN"


def make_init_data(fields: dict, bot_token: str) -> str:
    """Build a correctly signed initData query string."""
    pairs = dict(fields)
    data_check_string = "\n".join(f"{key}={value}" for key, value in sorted(pairs.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    pairs["hash"] = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    return urlencode(pairs)


def base_fields() -> dict:
    """Fresh valid initData fields with a JSON-encoded user."""
    return {
        "auth_date": str(int(time.time())),
        "query_id": "AAH-test",
        "user": json.dumps({"id": 42, "first_name": "Тест", "username": "tester"}, ensure_ascii=False),
    }


def test_valid_init_data() -> None:
    data = validate_init_data(make_init_data(base_fields(), BOT_TOKEN), BOT_TOKEN)
    assert data["user"]["id"] == 42
    assert data["user"]["first_name"] == "Тест"
    assert int(data["auth_date"]) > 0


def test_tampered_hash() -> None:
    raw = make_init_data(base_fields(), BOT_TOKEN)
    tampered = raw[:-4] + ("0000" if not raw.endswith("0000") else "1111")
    with pytest.raises(AuthError):
        validate_init_data(tampered, BOT_TOKEN)


def test_expired_init_data() -> None:
    fields = base_fields()
    fields["auth_date"] = str(int(time.time()) - 10)
    with pytest.raises(AuthError):
        validate_init_data(make_init_data(fields, BOT_TOKEN), BOT_TOKEN, max_age_seconds=1)


def test_missing_hash() -> None:
    with pytest.raises(AuthError):
        validate_init_data(urlencode(base_fields()), BOT_TOKEN)


def test_wrong_token() -> None:
    with pytest.raises(AuthError):
        validate_init_data(make_init_data(base_fields(), BOT_TOKEN), "999999:OTHER")
