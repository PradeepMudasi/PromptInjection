
import json
import os
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone

import jwt
from fastapi.exceptions import RequestValidationError
from backend.app.security.validation import validation_error
from fastapi import FastAPI, Depends, HTTPException
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from pwdlib import PasswordHash
from pwdlib.exceptions import HashVerificationError, UnknownHashError
from pydantic import BaseModel, Field, EmailStr

from database import get_connection, create_tables
from schemas import IndustrialInputRequest, IndustrialInputResponse


def signing_key():
    key = os.environ.get("SECRET_KEY", "")
    if len(key.encode()) < 32:
        raise RuntimeError("Set SECRET_KEY to at least 32 random bytes for the prototype")
    return key


@asynccontextmanager
async def lifespan(app):
    signing_key()
    create_tables()
    yield


app = FastAPI(
    lifespan=lifespan,
    title="Industrial AI Security Backend",
    description="Backend API for industrial AI assistant security",
    version="1.0.0"
)

ALGORITHM = "HS256"
app.add_exception_handler(RequestValidationError, validation_error)
ACCESS_TOKEN_EXPIRE_MINUTES = 30

password_hash = PasswordHash.recommended()
security = HTTPBearer(auto_error=False)


# ---------------- REQUEST MODELS ----------------

class UserRegister(BaseModel):
    username: str
    email: EmailStr
    password: str = Field(min_length=8)


class UserLogin(BaseModel):
    username: str
    password: str


# ---------------- AUTHENTICATION ----------------

def create_access_token(data: dict):
    to_encode = data.copy()
    expire = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )
    to_encode.update({"exp": expire})

    return jwt.encode(to_encode, signing_key(), algorithm=ALGORITHM)


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(security)
):
    if credentials is None:
        raise HTTPException(401, "Authentication required")
    try:
        payload = jwt.decode(
            credentials.credentials,
            signing_key(),
            algorithms=[ALGORITHM],
            options={"require": ["exp", "sub"]},
        )
        username = payload.get("sub")

        if not username:
            raise HTTPException(
                status_code=401,
                detail="Invalid authentication token"
            )

    except jwt.InvalidTokenError:
        raise HTTPException(
            status_code=401,
            detail="Invalid or expired token"
        )

    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        "SELECT * FROM users WHERE username = ?",
        (username,)
    )

    user = cursor.fetchone()
    conn.close()

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="User not found"
        )

    return dict(user)


def require_admin(
    current_user: dict = Depends(get_current_user)
):
    if current_user["role"] != "admin":
        raise HTTPException(
            status_code=403,
            detail="Admin access required"
        )
    return current_user


def require_user(
    current_user: dict = Depends(get_current_user)
):
    if current_user["role"] != "user":
        raise HTTPException(
            status_code=403,
            detail="User access required"
        )
    return current_user


# ---------------- BASIC ROUTES ----------------

@app.get("/")
def home():
    return {
        "success": True,
        "message": "Industrial AI Security Backend is running"
    }


@app.get("/health")
def health_check():
    return {
        "success": True,
        "message": "API is healthy"
    }


@app.get("/db-status")
def database_status():
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT COUNT(*) FROM users")
    user_count = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM industrial_inputs")
    input_count = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM factories")
    factory_count = cursor.fetchone()[0]

    cursor.execute("SELECT COUNT(*) FROM machines")
    machine_count = cursor.fetchone()[0]

    conn.close()

    return {
        "success": True,
        "database": "connected",
        "users": user_count,
        "industrial_inputs": input_count,
        "factories": factory_count,
        "machines": machine_count
    }


# ---------------- USER ROUTES ----------------

@app.post("/register")
def register(user: UserRegister):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        hashed_password = password_hash.hash(user.password)

        cursor.execute("""
            INSERT INTO users
            (username, email, password_hash, role)
            VALUES (?, ?, ?, ?)
        """, (
            user.username,
            user.email,
            hashed_password,
            "user"
        ))

        conn.commit()

        return {
            "success": True,
            "message": "User registered successfully",
            "username": user.username,
            "role": "user"
        }

    except Exception as error:
        conn.rollback()

        if "UNIQUE constraint failed" in str(error):
            raise HTTPException(
                status_code=409,
                detail="Username or email already exists"
            )

        raise HTTPException(
            status_code=500,
            detail="Registration failed"
        )

    finally:
        conn.close()


@app.post("/login")
def login(user: UserLogin):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        "SELECT * FROM users WHERE username = ?",
        (user.username,)
    )

    db_user = cursor.fetchone()
    conn.close()

    try:
        valid = db_user is not None and password_hash.verify(user.password, db_user["password_hash"])
    except (UnknownHashError, HashVerificationError):
        valid = False
    if not valid:
        raise HTTPException(
            status_code=401,
            detail="Invalid username or password"
        )

    token = create_access_token({
        "sub": db_user["username"]
    })

    return {
        "success": True,
        "message": "Login successful",
        "access_token": token,
        "token_type": "bearer",
        "username": db_user["username"],
        "role": db_user["role"]
    }


@app.get("/me")
def get_me(
    current_user: dict = Depends(get_current_user)
):
    return {
        "success": True,
        "user": {
            "id": current_user["id"],
            "username": current_user["username"],
            "email": current_user["email"],
            "role": current_user["role"]
        }
    }


@app.get("/admin")
def admin_dashboard(
    admin: dict = Depends(require_admin)
):
    return {
        "success": True,
        "message": "Welcome to Admin Dashboard",
        "admin": admin["username"],
        "role": admin["role"]
    }


@app.get("/user-dashboard")
def user_dashboard(
    user: dict = Depends(require_user)
):
    return {
        "success": True,
        "message": "Welcome to User Dashboard",
        "username": user["username"],
        "role": user["role"]
    }


# ---------------- INDUSTRIAL INPUT ROUTES ----------------

@app.post(
    "/api/v1/inputs",
    response_model=IndustrialInputResponse
)
def submit_industrial_input(
    request: IndustrialInputRequest,
    current_user: dict = Depends(get_current_user)
):
    conn = get_connection()
    cursor = conn.cursor()

    try:
        cursor.execute("""
            INSERT INTO industrial_inputs
            (source_type, source_id, factory_id, content, metadata, submitted_by)
            VALUES (?, ?, ?, ?, ?, ?)
        """, (
            request.source_type,
            request.source_id,
            request.factory_id,
            request.content,
            json.dumps(request.metadata or {}),
            current_user["id"]
        ))

        input_id = cursor.lastrowid
        conn.commit()

        return {
            "success": True,
            "message": "Industrial input received successfully",
            "input_id": input_id,
            "status": "pending_review"
        }

    except Exception:
        conn.rollback()
        raise HTTPException(
            status_code=500,
            detail="Could not save industrial input"
        )

    finally:
        conn.close()


@app.get("/api/v1/inputs")
def get_industrial_inputs(
    admin: dict = Depends(require_admin)
):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT * FROM industrial_inputs
        ORDER BY id DESC
    """)

    records = [dict(row) for row in cursor.fetchall()]
    conn.close()

    for record in records:
        record["metadata"] = json.loads(
            record["metadata"] or "{}"
        )

    return {
        "success": True,
        "count": len(records),
        "data": records
    }


# ---------------- FACTORY ROUTES ----------------

@app.get("/api/v1/factories")
def get_factories(
    current_user: dict = Depends(get_current_user)
):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("SELECT * FROM factories ORDER BY id")

    factories = [
        dict(row) for row in cursor.fetchall()
    ]

    conn.close()

    return {
        "success": True,
        "count": len(factories),
        "data": factories
    }


@app.get("/api/v1/factories/{factory_code}")
def get_factory(
    factory_code: str,
    current_user: dict = Depends(get_current_user)
):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute(
        "SELECT * FROM factories WHERE factory_code = ?",
        (factory_code,)
    )

    factory = cursor.fetchone()
    conn.close()

    if factory is None:
        raise HTTPException(
            status_code=404,
            detail="Factory not found"
        )

    return {
        "success": True,
        "data": dict(factory)
    }


# ---------------- MACHINE ROUTES ----------------

@app.get("/api/v1/machines")
def get_machines(
    current_user: dict = Depends(get_current_user)
):
    conn = get_connection()
    cursor = conn.cursor()

    cursor.execute("""
        SELECT
            machines.id,
            machines.machine_code,
            machines.name,
            machines.factory_code,
            machines.status,
            factories.name AS factory_name,
            factories.location AS factory_location
        FROM machines
        JOIN factories
        ON machines.factory_code = factories.factory_code
        ORDER BY machines.id
    """)

    machines = [
        dict(row) for row in cursor.fetchall()
    ]

    conn.close()

    return {
        "success": True,
        "count": len(machines),
        "data": machines
    }
