from fastapi import Depends, Request

from app.core.dependencies import get_current_user
from app.models.user import User
from app.services.request_limits import client_ip, reserve


def account_budget(bucket: str):
    def check(request: Request, user: User = Depends(get_current_user)):
        reserve(bucket, client_ip(request), user.id)

    return Depends(check)


def ip_budget(bucket: str):
    def check(request: Request):
        reserve(bucket, client_ip(request), None)

    return Depends(check)
