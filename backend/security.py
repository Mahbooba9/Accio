import hashlib
import json
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from backend.config import settings
from backend.database import get_db
from backend.models import User

DATASET_ALLERGENS = {"dairy", "egg", "gluten", "peanut", "shellfish", "soy", "tree_nut"}
ALLERGEN_ALIASES = {
    "peanuts": "peanut",
    "eggs": "egg",
    "soya": "soy",
    "soybean": "soy",
    "tree nut": "tree_nut",
    "tree nuts": "tree_nut",
    "tree-nut": "tree_nut",
    "tree-nuts": "tree_nut",
    "shrimp": "shellfish",
    "prawn": "shellfish",
    "prawns": "shellfish",
}


bearer = HTTPBearer(auto_error=False)


def hash_password(password: str) -> str:
    password_digest = hashlib.sha256(password.encode()).digest()
    return bcrypt.hashpw(password_digest, bcrypt.gensalt()).decode()


def verify_password(password: str, hashed: str) -> bool:
    password_digest = hashlib.sha256(password.encode()).digest()
    return bcrypt.checkpw(password_digest, hashed.encode())


def create_access_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode(
        {"sub": str(user_id), "iat": now, "exp": now + timedelta(minutes=settings.jwt_expire_minutes)},
        settings.jwt_secret,
        algorithm="HS256",
    )


def decode_access_token(token: str) -> int:
    try:
        payload = jwt.decode(token, settings.jwt_secret, algorithms=["HS256"])
        return int(payload["sub"])
    except (jwt.PyJWTError, KeyError, TypeError, ValueError) as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired bearer token") from exc


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer),
    db: Session = Depends(get_db),
) -> User:
    if credentials is None or credentials.scheme.lower() != "bearer":
        raise HTTPException(status_code=401, detail="Bearer token required")
    user = db.get(User, decode_access_token(credentials.credentials))
    if user is None:
        raise HTTPException(status_code=401, detail="User no longer exists")
    return user


def normalize_allergens(items: list[str]) -> list[str]:
    cleaned = {item.strip().casefold() for item in items if item.strip()}
    normalized = {ALLERGEN_ALIASES.get(item, item) for item in cleaned}
    unknown = normalized - DATASET_ALLERGENS
    if unknown:
        raise ValueError(f"Unsupported allergen value(s): {', '.join(sorted(unknown))}")
    return sorted(normalized)


def decode_allergens(value: str) -> list[str]:
    return json.loads(value)


def confirmation_digest(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()
