from contextlib import asynccontextmanager
import math
import os

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.database import init_db
from app.routers.ai import router as ai_router
from app.routers.alerts import router as alerts_router
from app.routers.complaints import router as complaints_router
from app.routers.demo import router as demo_router
from app.routers.devices import router as devices_router
from app.routers.health import router as health_router
from app.routers.passport import router as passport_router
from app.routers.readings import router as readings_router
from app.routers.thresholds import router as thresholds_router

# Allows http://localhost:5173 plus local/private-network IPs (192.168.*, 10.*, 172.16-31.*)
LOCAL_NETWORK_ORIGIN_REGEX = (
    r"^https?://("
    r"localhost|"
    r"127\.0\.0\.1|"
    r"192\.168\.\d{1,3}\.\d{1,3}|"
    r"10\.\d{1,3}\.\d{1,3}\.\d{1,3}|"
    r"172\.(1[6-9]|2\d|3[0-1])\.\d{1,3}\.\d{1,3}"
    r")(:\d+)?$"
)


def _sanitize_for_json(value):
    """Replace non-finite floats (NaN/Inf) and exception objects so 422 JSON never crashes."""
    if isinstance(value, float) and not math.isfinite(value):
        return str(value)
    if isinstance(value, Exception):
        return str(value)
    if isinstance(value, dict):
        return {k: _sanitize_for_json(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_sanitize_for_json(v) for v in value]
    return value


@asynccontextmanager
async def lifespan(_app: FastAPI):
    init_db()
    yield


app = FastAPI(title="JalSetu2 API", version="0.2.0", lifespan=lifespan)


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(_request: Request, exc: RequestValidationError):
    return JSONResponse(
        status_code=422,
        content={"detail": _sanitize_for_json(exc.errors())},
    )


# Explicit production CORS origins (comma-separated, e.g. https://jalsetu.example.com)
_RAW_ALLOWED_ORIGINS = os.getenv("ALLOWED_ORIGINS", "").strip()
ALLOWED_ORIGINS = [
    origin.strip().rstrip("/")
    for origin in _RAW_ALLOWED_ORIGINS.split(",")
    if origin.strip()
]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOWED_ORIGINS,
    allow_origin_regex=None if ALLOWED_ORIGINS else LOCAL_NETWORK_ORIGIN_REGEX,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(health_router)
app.include_router(readings_router)
app.include_router(devices_router)
app.include_router(thresholds_router)
app.include_router(passport_router)
app.include_router(alerts_router)
app.include_router(ai_router)
app.include_router(complaints_router)
app.include_router(demo_router)
