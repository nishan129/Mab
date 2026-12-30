"""Create the first admin account interactively without a default credential.

Run from the project root with the configured DATABASE_URL:
    .venv\\Scripts\\python.exe scripts\\bootstrap_admin.py
"""
from __future__ import annotations

import getpass
import sys
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select, update

from app.core.dependencies import ADMIN_ROLES
from app.core.password_policy import validate_new_password
from app.core.security import get_password_hash
from app.database import SessionLocal
from app.core.exceptions import BadRequestException
from app.models.user import User, UserCredential
from app.models.auth_state import RefreshToken
from app.models.wallet import Wallet
from app.services.auth_service import AuthService


def main() -> int:
    try:
        phone = AuthService._normalize_phone(input("Admin mobile number (include country code): "))
    except BadRequestException:
        print("Enter 10 to 15 digits, including country code.")
        return 2
    password = getpass.getpass("New admin password (minimum 12 characters): ")
    confirmation = getpass.getpass("Confirm password: ")
    if len(password) < 12 or password != confirmation:
        print("Passwords must match and contain at least 12 characters.")
        return 2
    try:
        validate_new_password(password)
    except ValueError:
        print("Password must meet the account password policy.")
        return 2

    with SessionLocal() as session:
        try:
            user = session.execute(select(User).where(User.mobile == phone).with_for_update()).scalars().first()
            if user:
                if user.role in ADMIN_ROLES:
                    print("An admin account already exists for that mobile number. No changes were made.")
                    return 3
                confirmation_text = input(f"Account {user.id} exists as {user.role}. Type PROMOTE to grant it admin access: ")
                if confirmation_text != "PROMOTE":
                    print("No changes were made.")
                    return 3
                user.role = "ADMIN"
                user.status = "ACTIVE"
                user.is_guest = False
                session.execute(update(RefreshToken).where(
                    RefreshToken.user_id == user.id, RefreshToken.revoked_at.is_(None),
                ).values(revoked_at=datetime.utcnow()))
                credential = session.execute(select(UserCredential).where(
                    UserCredential.user_id == user.id,
                    UserCredential.identity_type == "PHONE_PASSWORD",
                )).scalars().first()
                if credential:
                    credential.identifier = phone
                    credential.credential_hash = get_password_hash(password)
                else:
                    session.add(UserCredential(user_id=user.id, identity_type="PHONE_PASSWORD", identifier=phone,
                                               credential_hash=get_password_hash(password)))
                if not user.wallet:
                    session.add(Wallet(user_id=user.id))
            else:
                user = User(mobile=phone, nickname=f"Admin_{phone[-4:]}", role="ADMIN", status="ACTIVE", age_verified=True)
                session.add(user)
                session.flush()
                session.add(UserCredential(user_id=user.id, identity_type="PHONE_PASSWORD", identifier=phone,
                                           credential_hash=get_password_hash(password)))
                session.add(Wallet(user_id=user.id))
            session.commit()
            print(f"Admin account created for mobile ending {phone[-4:]} (user ID {user.id}).")
            print("Sign in through the normal login page, then open /admin.")
            return 0
        except Exception:
            session.rollback()
            raise


if __name__ == "__main__":
    raise SystemExit(main())
