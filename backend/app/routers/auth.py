import time

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from backend.app.security.auth import authenticate, current_user
from backend.app.db.connection import database
from backend.app.security.policy import Principal

router = APIRouter(prefix="/api/auth")


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(min_length=1, max_length=128)
    password: SecretStr = Field(min_length=1, max_length=1024)


@router.post("/login")
def login(body: Login, request: Request):
    client = request.client.host if request.client else "local"
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        now = int(time.time())
        conn.execute("DELETE FROM login_limits WHERE expires_at <= ?", (now,))
        row = conn.execute("SELECT * FROM login_limits WHERE client=?", (client,)).fetchone()
        if row and row["attempts"] >= 10:
            raise HTTPException(429, "Too many login attempts", headers={"Retry-After": str(row["expires_at"] - now)})
        conn.execute("""
            INSERT INTO login_limits VALUES (?, ?, 1)
            ON CONFLICT(client) DO UPDATE SET attempts=attempts+1
        """, (client, now + 60))
    return {"access_token": authenticate(body.username, body.password.get_secret_value()), "token_type": "bearer"}


@router.get("/me")
def me(user: Principal = Depends(current_user)):
    return {"id": user.id, "username": user.username, "role": user.role, "assets": sorted(user.assets)}
