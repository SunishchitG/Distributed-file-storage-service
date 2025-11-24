import argparse

from sqlalchemy import or_

from auth import get_password_hash
from db import Base, SessionLocal, User, engine


def create_user(username: str, email: str, password: str, role: str = "user") -> User:
    """Create a user via CLI while avoiding duplicates."""
    Base.metadata.create_all(bind=engine)

    with SessionLocal() as db:
        existing = (
            db.query(User)
            .filter(or_(User.email == email, User.username == username))
            .first()
        )
        if existing:
            raise ValueError("A user with this email or username already exists.")

        user = User(
            username=username,
            email=email,
            hashed_password=get_password_hash(password),
            role=role,
            is_admin=(role == "admin"),
        )

        db.add(user)
        db.commit()
        db.refresh(user)

        return user


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Create an application user.")
    parser.add_argument("--username", required=True)
    parser.add_argument("--email", required=True)
    parser.add_argument("--password", required=True)
    parser.add_argument("--role", default="user", choices=["user", "admin"])
    args = parser.parse_args()

    new_user = create_user(**vars(args))
    print(f"Created user {new_user.username} ({new_user.email}) with id={new_user.id}")
