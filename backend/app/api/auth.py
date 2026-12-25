"""Validation of Telegram Web App initData (HMAC-SHA256)."""

import hashlib
import hmac
import json
import time
from urllib.parse import parse_qsl


class AuthError(ValueError):
    """Raised when initData is missing, tampered with or expired."""


def validate_init_data(init_data: str, bot_token: str, max_age_seconds: int = 86400) -> dict:
    """Validate Telegram Web App initData and return its parsed fields.

    Args:
        init_data: Raw initData query string from Telegram.WebApp.initData.
        bot_token: Bot token used as the HMAC key source.
        max_age_seconds: Maximum allowed age of auth_date.

    Returns:
        Parsed fields; the "user" field is decoded into a dict when present.

    Raises:
        AuthError: If the hash is missing or invalid, or auth_date is too old.
    """
    pairs = dict(parse_qsl(init_data, keep_blank_values=True))
    received_hash = pairs.pop("hash", None)
    if not received_hash:
        raise AuthError("hash is missing")
    data_check_string = "\n".join(f"{key}={value}" for key, value in sorted(pairs.items()))
    secret_key = hmac.new(b"WebAppData", bot_token.encode(), hashlib.sha256).digest()
    computed = hmac.new(secret_key, data_check_string.encode(), hashlib.sha256).hexdigest()
    if not hmac.compare_digest(computed, received_hash):
        raise AuthError("hash mismatch")
    try:
        auth_date = int(pairs["auth_date"])
    except (KeyError, ValueError) as exc:
        raise AuthError("auth_date is missing or invalid") from exc
    if time.time() - auth_date > max_age_seconds:
        raise AuthError("initData has expired")
    result: dict = dict(pairs)
    if "user" in result:
        result["user"] = json.loads(result["user"])
    return result
