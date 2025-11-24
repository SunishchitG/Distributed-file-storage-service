from passlib.context import CryptContext
from sqlalchemy.orm import Session

from db import User, SessionLocal

pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()

def get_password_hash(password: str) -> str:
    return pwd_context.hash(password)


def verify_password(plain_password: str, hashed_password: str) -> bool:
    return pwd_context.verify(plain_password, hashed_password)


def create_user(db: Session, username: str, email: str, password: str, role: str = "user"):
    hashed_pw = get_password_hash(password)
    user = User(
        username=username,
        email=email,
        hashed_password=hashed_pw,
        role=role,
        is_admin=(role == "admin"),
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user

def authenticate_user(db: Session, email: str, password: str):
    user = db.query(User).filter(User.email == email).first()
    if not user or not verify_password(password, user.hashed_password):
        return None
    return user

def get_logged_in_user(request, db: Session):
    email = request.session.get("user_email")
    if not email:
        return None
    return db.query(User).filter(User.email == email).first()
