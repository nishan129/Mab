"""Provision an operator authenticator from a trusted shell with database access."""

import getpass
import sys
import time
import warnings
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import select, text

from app.core.dependencies import ADMIN_ROLES, ROLE_CHANGE_LOCK
from app.database import SessionLocal
from app.models.auth_state import AdminAuthenticator
from app.models.user import User, UserCredential
from app.services.admin_mfa import encrypt_seed, matching_step, parse_seed
from app.services.admin_service import AdminService


def main() -> int:
    warnings.filterwarnings("error", category=getpass.GetPassWarning)
    user_id = input("Existing operator's numeric user ID: ").strip()
    if not user_id.isascii() or not user_id.isdigit():
        return 2
    try:
        seed = parse_seed(getpass.getpass("Authenticator Base32 seed: "))
    except ValueError:
        print("Invalid authenticator seed.")
        return 2
    step = matching_step(seed, getpass.getpass("Current authenticator code: "), -1, time.time())
    if step is None:
        print("Authenticator verification failed.")
        return 2
    with SessionLocal.begin() as db:
        db.execute(text("SELECT pg_advisory_xact_lock(:key)"), {"key": ROLE_CHANGE_LOCK})
        actor = db.get(User, int(user_id), with_for_update=True)
        if not actor or actor.role not in ADMIN_ROLES or actor.status != "ACTIVE" or actor.is_guest:
            print("Select an active operator account.")
            return 3
        password_id = db.scalar(select(UserCredential.id).where(
            UserCredential.user_id == actor.id, UserCredential.identity_type == "PHONE_PASSWORD",
            UserCredential.credential_hash.is_not(None),
        ).limit(1))
        if password_id is None:
            print("The operator must have an account password.")
            return 3
        if db.get(AdminAuthenticator, actor.id):
            print("This operator already has an authenticator.")
            return 3
        first_super_admin = db.scalar(select(User.id).where(User.role == "SUPER_ADMIN").limit(1)) is None
        if first_super_admin and input("Type BOOTSTRAP to grant this operator the first Super Admin role: ") != "BOOTSTRAP":
            return 3
        if first_super_admin:
            actor.role = "SUPER_ADMIN"
        key_id, ciphertext = encrypt_seed(seed)
        db.add(AdminAuthenticator(user_id=actor.id, key_id=key_id, encrypted_seed=ciphertext, last_used_step=step))
        AdminService.log_action(db, None, "OPERATOR_TOTP_ENROLLMENT", "USER", str(actor.id))
        if first_super_admin:
            AdminService.log_action(db, None, "BOOTSTRAP_SUPER_ADMIN", "USER", str(actor.id))
    print("Enrollment saved. Sign in again before using operator permissions.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
