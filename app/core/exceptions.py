from typing import Optional, Any
import logging
from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.config import settings
from app.core.http_security import security_headers
from app.core.password_policy import SIGNUP_PASSWORD_RULES

logger = logging.getLogger("api_errors")


class AppException(Exception):
    def __init__(
        self,
        status: int = 2,
        message: str = "Application error",
        message_code: Optional[str] = None,
        data: Any = None
    ):
        self.status = status
        self.message = message
        self.message_code = message_code
        self.data = data
        super().__init__(self.message)


class UnauthorizedException(AppException):
    def __init__(self, message: str = "Session expired or invalid token", message_code: str = "ERR_UNAUTHORIZED"):
        super().__init__(status=2, message=message, message_code=message_code)


class AccountHoldException(AppException):
    def __init__(self, message: str = "Please contact customer support for more information", message_code: str = "ERR_ACCOUNT_HOLD"):
        super().__init__(status=8, message=message, message_code=message_code)


class InvalidInviteException(AppException):
    def __init__(self, message: str = "Invalid invite code", message_code: str = "ERR_INVALID_INVITE"):
        super().__init__(status=14, message=message, message_code=message_code)


class TurnstileRequiredException(AppException):
    def __init__(self, message: str = "Cloudflare Turnstile verification required", message_code: str = "ERR_TURNSTILE_REQUIRED"):
        super().__init__(status=25, message=message, message_code=message_code)


class BadRequestException(AppException):
    def __init__(self, message: str = "Invalid request", message_code: Optional[str] = None, data: Any = None):
        super().__init__(status=400, message=message, message_code=message_code, data=data)


async def app_exception_handler(request: Request, exc: AppException) -> JSONResponse:
    content = {
        "status": exc.status,
        "message": exc.message,
        "data": exc.data
    }
    if exc.message_code:
        content["messageCode"] = exc.message_code
    return JSONResponse(status_code=401 if isinstance(exc, UnauthorizedException) else 200, content=content)


_SIGNUP_FIELDS = {
    "signupUserId": ("signupUserId", "Use 3–30 letters, numbers, dots, hyphens or underscores. Start with a letter or number."),
    "phone": ("phone", "Enter a valid mobile number with its country code."),
    "firebaseIdToken": ("verification", "Request a new OTP and verify your mobile number again."),
    "pwd": ("pwd", "Your password must be exactly 8 characters long."),
    "referrer": ("referrer", "Use a referral code of up to 100 characters or leave it blank."),
    "age": ("age", "Check that you meet the age requirement for registration."),
}


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    # Input can appear in custom messages, context, and user-provided mapping keys.
    messages = {
        "missing": "A required field is missing.",
        "json_invalid": "The request body must contain valid JSON.",
        "string_type": "A field must be text.",
        "string_too_short": "A text field is too short.",
        "string_too_long": "A text field is too long.",
    }
    signup = getattr(request.scope.get("route"), "name", None) == "phone_registration"
    errors = []
    for error in exc.errors():
        error_type = error.get("type")
        location = error.get("loc") or ()
        source = location[0] if location and location[0] in ("body", "path", "query", "header", "cookie") else "request"
        # Only return known signup fields and fixed messages, never input or validator context.
        if signup and source == "body" and len(location) == 2 and location[1] in _SIGNUP_FIELDS:
            field, message = _SIGNUP_FIELDS[location[1]]
            if field == "pwd":
                if error_type in SIGNUP_PASSWORD_RULES:
                    message = SIGNUP_PASSWORD_RULES[error_type][1]
                elif error_type == "string_pattern_mismatch":
                    message = "Use only letters A–Z, a–z, numbers, @ and # in your password."
                elif error_type == "value_error":
                    message = "This password is too common. Choose a different one."
            errors.append({"type": "invalid_value", "loc": ["body", field], "msg": message})
            continue
        errors.append({
            "type": error_type if error_type in messages else "invalid_value",
            "loc": [source],
            "msg": messages.get(error_type, "A field has an invalid value."),
        })
    return JSONResponse(
        status_code=200,
        content={
            "status": 400,
            "message": errors[0]["msg"] if errors else "Invalid request.",
            "messageCode": "ERR_VALIDATION",
            "data": errors
        }
    )


async def http_exception_handler(request: Request, exc: StarletteHTTPException) -> JSONResponse:
    detail = exc.detail
    message = detail if isinstance(detail, str) else "The request could not be completed."
    return JSONResponse(status_code=exc.status_code, content={
        "status": exc.status_code, "message": message, "data": None,
    }, headers=exc.headers)


async def unhandled_exception_handler(request: Request, exc: Exception) -> JSONResponse:
    route = request.scope.get("route")
    logger.error("Unhandled API error method=%s route=%s type=%s",
                 request.method, getattr(route, "path", "-"), type(exc).__name__)
    return JSONResponse(status_code=500, content={
        "status": 500, "message": "The server could not complete the request. Please try again.", "data": None,
    }, headers=security_headers(settings.ENVIRONMENT == "production"))
