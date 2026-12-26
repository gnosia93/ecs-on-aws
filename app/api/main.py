"""api: public entrypoint behind ALB.

- GET  /health          : ALB / container health check
- GET  /                : 태스크 메타데이터 (task ARN, AZ, launch type, capacity provider)
- GET  /products        : inventory 서비스 호출 (Service Connect: http://inventory:8080)
- POST /orders/bulk     : SQS 로 주문 메시지 N개 발행 (worker 오토스케일링 실습)
- GET  /burn?ms=200     : CPU 부하 (api 오토스케일링 실습)
- GET  /leak?mb=50      : 메모리 누수 시뮬레이션 (OOM 트러블슈팅)
"""

import json
import logging
import os
import random
import sys
import time
import uuid

import boto3
import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

VERSION = os.environ.get("APP_VERSION", "dev")
INVENTORY_URL = os.environ.get("INVENTORY_URL", "http://inventory:8080")
QUEUE_URL = os.environ.get("QUEUE_URL")
FAIL_RATE = float(os.environ.get("FAIL_RATE", "0"))


class JsonFormatter(logging.Formatter):
    def format(self, record):
        payload = {
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S", time.gmtime(record.created)),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "version": VERSION,
        }
        payload.update(getattr(record, "extra_fields", {}))
        return json.dumps(payload, ensure_ascii=False)


handler = logging.StreamHandler(sys.stdout)
handler.setFormatter(JsonFormatter())
logging.basicConfig(level=logging.INFO, handlers=[handler], force=True)
log = logging.getLogger("api")
logging.getLogger("httpx").setLevel(logging.WARNING)


def _task_metadata() -> dict:
    uri = os.environ.get("ECS_CONTAINER_METADATA_URI_V4")
    if not uri:
        return {}
    try:
        task = httpx.get(f"{uri}/task", timeout=2).json()
        return {
            "taskArn": task.get("TaskARN"),
            "az": task.get("AvailabilityZone"),
            "launchType": task.get("LaunchType"),
            "family": task.get("Family"),
            "revision": task.get("Revision"),
        }
    except Exception as e:  # noqa: BLE001
        log.warning(f"metadata lookup failed: {e}")
        return {}


app = FastAPI()
META = _task_metadata()
sqs = boto3.client("sqs") if QUEUE_URL else None
client = httpx.AsyncClient(timeout=5)
_leak: list[bytearray] = []


@app.middleware("http")
async def access_log(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    ms = round((time.perf_counter() - start) * 1000, 1)
    log.info(
        "request",
        extra={"extra_fields": {
            "path": request.url.path,
            "method": request.method,
            "status": response.status_code,
            "latency_ms": ms,
            "trace_id": request.headers.get("x-amzn-trace-id"),
        }},
    )
    return response


@app.get("/health")
async def health():
    return {"status": "ok"}


@app.get("/")
async def root():
    return {"service": "api", "version": VERSION, **META}


@app.get("/version")
async def version():
    return {"version": VERSION}


@app.get("/products")
async def products():
    if FAIL_RATE and random.random() < FAIL_RATE:
        log.error("injected failure", extra={"extra_fields": {"fail_rate": FAIL_RATE}})
        return JSONResponse({"error": "injected failure", "version": VERSION}, status_code=500)
    try:
        r = await client.get(f"{INVENTORY_URL}/stock")
        r.raise_for_status()
    except httpx.HTTPError as e:
        log.error("inventory call failed", extra={"extra_fields": {"error": repr(e)}})
        raise HTTPException(status_code=503, detail=f"inventory unavailable: {e!r}")
    return {"version": VERSION, "az": META.get("az"), "inventory": r.json()}


@app.post("/orders/bulk")
async def orders_bulk(count: int = 100):
    if not sqs:
        raise HTTPException(status_code=500, detail="QUEUE_URL not configured")
    count = max(1, min(count, 5000))
    sent = 0
    while sent < count:
        batch = [
            {"Id": str(i), "MessageBody": json.dumps({"orderId": str(uuid.uuid4()), "qty": random.randint(1, 5)})}
            for i in range(min(10, count - sent))
        ]
        sqs.send_message_batch(QueueUrl=QUEUE_URL, Entries=batch)
        sent += len(batch)
    return {"enqueued": sent}


@app.get("/burn")
def burn(ms: int = 200):
    # sync 함수 -> threadpool 에서 실행되어 이벤트 루프를 막지 않는다
    end = time.perf_counter() + min(ms, 5000) / 1000
    x = 0
    while time.perf_counter() < end:
        x += 1
    return {"burned_ms": ms, "iterations": x}


@app.get("/leak")
def leak(mb: int = 50):
    _leak.append(bytearray(mb * 1024 * 1024))
    return {"leaked_mb_total": sum(len(b) for b in _leak) // (1024 * 1024)}
