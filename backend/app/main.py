from contextlib import asynccontextmanager

import os
import sqlite3

from fastapi import Depends, FastAPI
from fastapi.exceptions import RequestValidationError

from backend.app.db.connection import database, initialize
from backend.app.routers import (
    actions,
    audit,
    auth,
    benchmarks,
    chat,
    documents,
    integrations,
    scan,
)
from backend.app.services import gateway, metrics
from backend.app.services.dlp import registry
from backend.app.services.readiness import check_ollama
from backend.app.security.auth import current_user, signing_key
from backend.app.security.validation import validation_error


@asynccontextmanager
async def lifespan(app):
    signing_key()
    initialize()
    gateway.configure(app)
    metrics.sync_reports()
    yield


app = FastAPI(title="SentinelAI", lifespan=lifespan)
app.add_exception_handler(RequestValidationError, validation_error)
app.include_router(auth.router)
app.include_router(benchmarks.router)
app.include_router(documents.router)
app.include_router(actions.router)
for router in (scan.router, integrations.router, chat.router, audit.router):
    app.include_router(router)


@app.get("/api/health", dependencies=[Depends(current_user)])
def health(deps=Depends(gateway.providers)):
    checks = {}
    try:
        with database() as db:
            db.execute("SELECT id FROM users LIMIT 1").fetchone()
        checks["database"] = "ready"
    except sqlite3.Error:
        checks["database"] = "unavailable"
    try:
        registry()
        checks["dlp_registry"] = "ready"
    except (ValueError, sqlite3.Error, OSError):
        checks["dlp_registry"] = "unavailable"
    try:
        checks["classifier"] = (
            "ready"
            if deps.detector and len(deps.detector.predict(["Equipment reading."])) == 1
            else "unavailable"
        )
    except (RuntimeError, ValueError):
        checks["classifier"] = "unavailable"
    available, _ = check_ollama(
        os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434"),
        os.getenv("OLLAMA_MODEL", "qwen3:4b"),
    )
    checks["ollama_model"] = "ready" if available else "unavailable"
    return checks
