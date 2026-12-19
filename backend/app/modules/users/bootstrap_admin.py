import argparse

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database.session import get_engine
from app.modules.users.models import User, UserRole


def main() -> None:
    parser = argparse.ArgumentParser(description="Promote a registered active user to admin locally.")
    parser.add_argument("email", help="Email of the existing registered account")
    args = parser.parse_args()

    with Session(get_engine()) as db:
        user = db.scalar(
            select(User).where(User.email == args.email.strip().lower()).with_for_update()
        )
        if user is None or not user.is_active:
            parser.error("The account must already be registered and active.")

        user.role = UserRole.ADMIN
        db.commit()

    print("Account promoted to admin.")


if __name__ == "__main__":
    main()
