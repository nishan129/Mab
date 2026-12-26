from typing import Optional, Any
import logging
from fastapi import Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from app.config import settings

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


async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    errors = exc.errors()
    # Admin verification is submitted alongside the action. Malformed JSON can
    # place the whole request in a validation error, including both factors.
    if request.url.path.startswith("/api/admin/") or request.url.path == f"{settings.API_V1_STR}/account/register":
        errors = [{key: item[key] for key in ("type", "loc", "msg") if key in item} for item in errors]
    first_error = errors[0] if errors else {}
    msg = f"{first_error.get('loc', ['parameter'])[-1]}: {first_error.get('msg', 'validation error')}"
    return JSONResponse(
        status_code=200,
        content={
            "status": 400,
            "message": msg,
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
    logger.exception("Unhandled API error for %s %s", request.method, request.url.path, exc_info=exc)
    return JSONResponse(status_code=500, content={
        "status": 500, "message": "The server could not complete the request. Please try again.", "data": None,
    })
