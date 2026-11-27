from typing import Generic, TypeVar, Optional, Dict, Any
from pydantic import BaseModel

T = TypeVar("T")


class ApiResponse(BaseModel, Generic[T]):
    status: int = 200
    message: Optional[str] = "Success"
    messageCode: Optional[str] = None
    messageArgs: Optional[Dict[str, Any]] = None
    data: Optional[T] = None


def success_response(data: Any = None, message: str = "Success", message_code: Optional[str] = None) -> Dict[str, Any]:
    resp = {"status": 200, "message": message, "data": data}
    if message_code:
        resp["messageCode"] = message_code
    return resp


def error_response(status: int = 2, message: str = "Error", message_code: Optional[str] = None, data: Any = None) -> Dict[str, Any]:
    resp = {"status": status, "message": message, "data": data}
    if message_code:
        resp["messageCode"] = message_code
    return resp
