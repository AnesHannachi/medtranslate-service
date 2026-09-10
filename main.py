import json

from fastapi import FastAPI, HTTPException, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.routers.translate import router as translate_router
from app.routers.structured import router as structured_router
from app.schemas import HealthResponse

app = FastAPI()


@app.exception_handler(HTTPException)
async def http_exception_handler(_: Request, exc: HTTPException) -> JSONResponse:
    """Return application errors without FastAPI's default `detail` wrapper."""
    content = exc.detail if isinstance(exc.detail, dict) and "error" in exc.detail else {
        "success": False,
        "request_id": "unknown",
        "error": {"code": "INVALID_INPUT", "message": str(exc.detail), "details": None},
    }
    return JSONResponse(status_code=exc.status_code, content=content)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request: Request, exc: RequestValidationError) -> JSONResponse:
    """Return request-validation failures in the documented error format."""
    try:
        body = json.loads((await request.body()) or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError):
        body = {}
    request_id = body.get("request_id") if isinstance(body, dict) else None
    return JSONResponse(
        status_code=422,
        content={
            "success": False,
            "request_id": request_id if isinstance(request_id, str) and request_id else "unknown",
            "error": {
                "code": "INVALID_INPUT",
                "message": "Request validation failed.",
                "details": {"errors": jsonable_encoder(exc.errors())},
            },
        },
    )


@app.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    return {"status": "ok", "version": "1.0.0"}


@app.get("/")
async def root():
    return {"message": "welcome to medtranslate service"}


app.include_router(translate_router)
app.include_router(structured_router)
