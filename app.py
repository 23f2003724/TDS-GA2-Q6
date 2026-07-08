import json
import logging
import os
import time
import uuid
from collections import deque
from datetime import datetime, timezone

from fastapi import FastAPI, Query, Request
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, generate_latest


APP_EMAIL = os.getenv("APP_EMAIL", "replace-with-your-email@example.com")
START_TIME = time.monotonic()
LOG_LIMIT = int(os.getenv("LOG_LIMIT", "1000"))

app = FastAPI(title="Observable FastAPI Service")
request_logs = deque(maxlen=LOG_LIMIT)

http_requests_total = Counter(
    "http_requests_total",
    "Total number of HTTP requests received by the service.",
)

logger = logging.getLogger("observable_service")
logger.setLevel(logging.INFO)
handler = logging.StreamHandler()
handler.setFormatter(logging.Formatter("%(message)s"))
logger.handlers.clear()
logger.addHandler(handler)
logger.propagate = False


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def write_request_log(entry: dict) -> None:
    request_logs.append(entry)
    logger.info(json.dumps(entry, separators=(",", ":")))


@app.middleware("http")
async def metrics_and_logging_middleware(request: Request, call_next):
    request_id = request.headers.get("x-request-id") or str(uuid.uuid4())
    started = time.perf_counter()
    status_code = 500

    try:
        response = await call_next(request)
        status_code = response.status_code
    except Exception:
        duration_ms = round((time.perf_counter() - started) * 1000, 3)
        http_requests_total.inc()
        write_request_log(
            {
                "level": "error",
                "ts": utc_now_iso(),
                "path": request.url.path,
                "method": request.method,
                "status_code": status_code,
                "duration_ms": duration_ms,
                "request_id": request_id,
            }
        )
        raise

    duration_ms = round((time.perf_counter() - started) * 1000, 3)
    http_requests_total.inc()
    response.headers["x-request-id"] = request_id
    write_request_log(
        {
            "level": "info",
            "ts": utc_now_iso(),
            "path": request.url.path,
            "method": request.method,
            "status_code": status_code,
            "duration_ms": duration_ms,
            "request_id": request_id,
        }
    )
    return response


@app.get("/work")
async def work(n: int = Query(1, ge=0)):
    checksum = 0
    for i in range(n):
        checksum = (checksum + (i * i)) % 1_000_000_007

    return {"email": APP_EMAIL, "done": n}


@app.get("/metrics")
async def metrics():
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/healthz")
async def healthz():
    return {"status": "ok", "uptime_s": time.monotonic() - START_TIME}


@app.get("/logs/tail")
async def logs_tail(limit: int = Query(10, ge=1, le=LOG_LIMIT)):
    return JSONResponse(list(request_logs)[-limit:])
