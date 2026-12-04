from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.exceptions import RequestValidationError

from backend.app.db.connection import initialize
from backend.app.routers import actions, audit, auth, chat, documents, integrations, scan
from backend.app.services import gateway
from backend.app.security.auth import signing_key
from backend.app.security.validation import validation_error


@asynccontextmanager
async def lifespan(app):
    signing_key()
    initialize()
    gateway.configure(app)
    yield


app = FastAPI(title="SentinelAI", lifespan=lifespan)
app.add_exception_handler(RequestValidationError, validation_error)
app.include_router(auth.router)
app.include_router(documents.router)
app.include_router(actions.router)
for router in (scan.router, integrations.router, chat.router, audit.router):
    app.include_router(router)
