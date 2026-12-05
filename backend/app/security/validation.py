from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


async def validation_error(request: Request, error: RequestValidationError):
    # Validation locations and messages can contain caller-supplied field names.
    return JSONResponse(status_code=422, content={"detail": "Invalid request fields"})
