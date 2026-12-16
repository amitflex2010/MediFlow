"""Operational commands:  python -m app.cli create-super-admin | seed-demo"""

import argparse
import getpass
import os
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlalchemy import select

from app.core.permissions import Role
from app.core.security import hash_password, password_is_strong
from app.db import models  # noqa: F401
from app.db.session import SessionLocal
from app.modules.identity.models import Membership, User


def create_super_admin(email: str, name: str, password: str) -> None:
    try:  # the rule sign-in applies: an account it would refuse is of no use
        TypeAdapter(EmailStr).validate_python(email)
    except ValidationError:
        sys.exit("That email address is not valid for signing in")
    if not password_is_strong(password):
        sys.exit("Password needs 10+ characters with letters and digits")
    with SessionLocal() as db:
        if db.scalar(select(User.id).where(User.email == email.lower())):
            sys.exit("User already exists")
        user = User(
            email=email.lower(), full_name=name, status="active", password_hash=hash_password(password)
        )
        db.add(user)
        db.flush()
        db.add(Membership(user_id=user.id, clinic_id=None, role=Role.SUPER_ADMIN))
        db.commit()
    print(f"Super admin created: {email}")


def seed_demo() -> None:
    """Two demo tenants with clinics and staff, for local development only."""
    from app.core.config import get_settings
    from app.modules.identity import service as users
    from app.modules.identity.schemas import UserCreate
    from app.modules.tenants import service as tenants
    from app.modules.tenants.schemas import ClinicCreate, TenantCreate

    if get_settings().environment != "development":
        sys.exit("seed-demo only runs in the development environment")
    pw = "Demo-passw0rd1"
    with SessionLocal() as db:
        root = db.scalar(select(User).join(Membership).where(Membership.role == Role.SUPER_ADMIN))
        if root is None:
            sys.exit("Create a super admin first")
        for slug, label in (("sunrise", "Sunrise Health"), ("greenleaf", "Greenleaf Clinics")):
            if db.scalar(select(User.id).where(User.email == f"owner@{slug}.demo")):
                continue
            t, owner, tok = tenants.create_tenant(
                db,
                TenantCreate(
                    name=label, slug=slug, owner_email=f"owner@{slug}.demo", owner_name="Demo Owner"
                ),
                root,
            )
            users.consume_token(db, "activation", tok, pw)
            clinics = [
                tenants.create_clinic(db, t.id, ClinicCreate(name=f"{label} {n}", code=c), root)
                for n, c in (("Central", "CEN"), ("North", "NTH"))
            ]
            for role, who in (("doctor", "doctor"), ("receptionist", "reception")):
                u, t2 = users.create_user(
                    db,
                    t.id,
                    UserCreate(
                        email=f"{who}@{slug}.demo",
                        full_name=f"Demo {who.title()}",
                        role=role,  # type: ignore[arg-type]
                        clinic_ids=[clinics[0].id],
                    ),
                    owner,
                )
                users.consume_token(db, "activation", t2, pw)
        print(f"Demo data ready. Password for demo users: {pw}")


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sa = sub.add_parser("create-super-admin")
    sa.add_argument("--email", required=True)
    sa.add_argument("--name", default="Platform Admin")
    sub.add_parser("seed-demo")
    args = parser.parse_args()
    if args.cmd == "create-super-admin":
        pw = os.environ.get("SUPER_ADMIN_PASSWORD") or getpass.getpass("Password: ")
        create_super_admin(args.email, args.name, pw)
    else:
        seed_demo()


if __name__ == "__main__":
    main()
