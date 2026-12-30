"""Shared password validation, including the legacy bcrypt input boundary."""
import re

SIGNUP_PASSWORD_RULES = {
    "signup_uppercase": (r"[A-Z]", "Add an uppercase letter (A–Z) to your password."),
    "signup_lowercase": (r"[a-z]", "Add a lowercase letter (a–z) to your password."),
    "signup_number": (r"[0-9]", "Add a number to your password."),
    "signup_symbol": (r"[@#]", "Add @ or # to your password."),
}

COMMON_PASSWORDS = {
    "password1234", "password12345", "qwerty123456", "123456789012",
    "letmein12345", "welcome12345", "admin1234567", "iloveyou1234",
}


def validate_password_length(value: str | None) -> str | None:
    if value is None:
        return value
    if len(value.encode("utf-8")) > 72:
        raise ValueError("Password must be at most 72 bytes")
    return value


def validate_new_password(value: str) -> str:
    validate_password_length(value)
    normalized = re.sub(r"[^a-z0-9]", "", value.casefold())
    common_prefixes = ("password", "qwerty", "123456", "letmein", "welcome", "admin",
        "iloveyou", "dragon", "monkey", "football", "baseball", "abc123")
    if (value.casefold() in COMMON_PASSWORDS or len(set(value)) == 1
            or any(normalized.startswith(prefix) for prefix in common_prefixes)):
        raise ValueError("Choose a less common password")
    if value.isdigit() or value.casefold() in {"qwertyuiop123", "asdfghjkl123", "zxcvbnm12345"}:
        raise ValueError("Choose a less common password")
    return value
