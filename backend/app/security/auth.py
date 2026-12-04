import hashlib
import hmac
import os
import re
import secrets
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from backend.app.db.connection import database
from backend.app.security.policy import Principal

bearer = HTTPBearer(auto_error=False)


def signing_key():
    key = os.environ.get("SENTINEL_SIGNING_KEY", "")
    if len(key.encode()) < 32:
        raise RuntimeError("Set SENTINEL_SIGNING_KEY to at least 32 random bytes")
    return key


def password_hash(password, salt=None):
    salt = secrets.token_bytes(16) if salt is None else salt
    digest = hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=3, maxmem=64*1024**2)
    return f"scrypt-v1:{salt.hex()}:{digest.hex()}"


def authenticate(username, password):
    with database() as conn:
        row = conn.execute("SELECT * FROM users WHERE username=?", (username,)).fetchone()
    stored = row["password_hash"] if row else ""
    match = re.fullmatch(r"scrypt-v1:([a-f0-9]{32}):[a-f0-9]{128}", stored) if isinstance(stored,str) else None
    salt = bytes.fromhex(match[1]) if match else bytes(16)
    candidate = password_hash(password, salt)
    verified = match is not None and hmac.compare_digest(candidate, stored)
    if not verified or not row or not row["active"]:
        raise HTTPException(401, "Invalid credentials")
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": row["id"], "exp": now + timedelta(minutes=30)}, signing_key(), algorithm="HS256")


def current_user(credentials: HTTPAuthorizationCredentials | None = Depends(bearer)):
    if not credentials:
        raise HTTPException(401, "Authentication required")
    try:
        claims = jwt.decode(credentials.credentials, signing_key(), algorithms=["HS256"],
                            options={"require": ["sub", "exp"]})
    except jwt.InvalidTokenError:
        raise HTTPException(401, "Invalid or expired token") from None
    with database() as conn:
        conn.execute("BEGIN")
        row = conn.execute("SELECT * FROM users WHERE id=? AND active=1", (claims["sub"],)).fetchone()
        if not row:
            raise HTTPException(401, "Account unavailable")
        assets = conn.execute("SELECT asset_id FROM user_assets WHERE user_id=?", (row["id"],))
        return Principal(row["id"], row["username"], row["role"], frozenset(r[0] for r in assets), True)
