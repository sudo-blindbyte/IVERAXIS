"""Promote a platform superadmin from CLI: python -m app.bootstrap_admin <email> [--verify]"""
import sys

from sqlalchemy import select

from .db import SessionLocal
from .models import User, now


def main() -> None:
    if len(sys.argv) < 2:
        print("Usage: python -m app.bootstrap_admin <email> [--verify]")
        sys.exit(1)
    email = sys.argv[1].strip().lower()
    verify = "--verify" in sys.argv[2:]
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == email))
        if not u:
            print(f"No user found with email: {email}. Register first.")
            sys.exit(1)
        u.is_superadmin = True
        if verify and not u.email_verified_at:
            u.email_verified_at = now()
        db.commit()
        print(f"Promoted {u.email} to superadmin{' (and verified email)' if verify else ''}.")


if __name__ == "__main__":
    main()
