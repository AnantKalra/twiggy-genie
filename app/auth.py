"""Passwords and tokens.

- Passwords are hashed with scrypt (Python standard library) plus a random salt.
- A token is a random string given to the user at login/signup. We store only its
  SHA-256 hash. The same token works for the REST API and as the MCP bearer token.
"""
import hashlib
import hmac
import secrets

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import ApiToken, User


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored: str | None) -> bool:
    if not stored:
        return False
    _, salt_hex, digest_hex = stored.split("$")
    digest = hashlib.scrypt(password.encode(), salt=bytes.fromhex(salt_hex), n=2**14, r=8, p=1)
    return hmac.compare_digest(digest.hex(), digest_hex)  # constant-time compare


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def issue_token(db: Session, user: User) -> str:
    token = "tg_" + secrets.token_urlsafe(32)
    db.add(ApiToken(user_id=user.id, token_hash=_hash_token(token)))
    db.commit()
    return token


def user_from_token(db: Session, token: str) -> User | None:
    row = db.scalar(select(ApiToken).where(ApiToken.token_hash == _hash_token(token)))
    return db.get(User, row.user_id) if row else None


_bearer = HTTPBearer(auto_error=False)


def current_user(creds: HTTPAuthorizationCredentials | None = Depends(_bearer),
                 db: Session = Depends(get_db)) -> User:
    """FastAPI dependency: routes that list `user: User = Depends(current_user)` require login."""
    user = user_from_token(db, creds.credentials) if creds else None
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing or invalid bearer token",
                            headers={"WWW-Authenticate": "Bearer"})
    return user
