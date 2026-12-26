"""inventory: internal service exposed only through Service Connect.

DB_PASSWORD 는 Secrets Manager 에서 execution role 로 주입된다. 값은 절대 로그/응답에 남기지 않는다.

/admin/fault 는 "이 태스크 하나만" 장애를 일으키기 위한 실습용 엔드포인트다 (Module 12).
상태는 프로세스 메모리에만 있으므로 태스크마다 독립적이다.
  curl -XPOST 'localhost:8080/admin/fault?fail_rate=1.0&latency_ms=0'
"""

import asyncio
import json
import logging
import os
import random
import sys
import time
import urllib.request

from fastapi import FastAPI
from fastapi.responses import JSONResponse

LATENCY_MS = int(os.environ.get("LATENCY_MS", "20"))
DB_CONFIGURED = bool(os.environ.get("DB_PASSWORD"))

logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(message)s", force=True)
log = logging.getLogger("inventory")


def _task_metadata() -> dict:
    uri = os.environ.get("ECS_CONTAINER_METADATA_URI_V4")
    if not uri:
        return {}
    try:
        with urllib.request.urlopen(f"{uri}/task", timeout=2) as r:
            task = json.loads(r.read())
        return {"taskId": task.get("TaskARN", "").split("/")[-1], "az": task.get("AvailabilityZone")}
    except Exception as e:  # noqa: BLE001
        log.info(json.dumps({"msg": "metadata lookup failed", "error": str(e)}))
        return {}


META = _task_metadata()
FAULT = {"fail_rate": 0.0, "latency_ms": 0}

app = FastAPI()
log.info(json.dumps({"msg": "startup", "db_configured": DB_CONFIGURED, **META}))

ITEMS = ["keyboard", "mouse", "monitor", "dock", "headset"]


@app.get("/health")
async def health():
    return {"status": "ok", "db_configured": DB_CONFIGURED}


@app.get("/stock")
async def stock():
    await asyncio.sleep((LATENCY_MS + FAULT["latency_ms"]) / 1000)
    if FAULT["fail_rate"] and random.random() < FAULT["fail_rate"]:
        return JSONResponse({"error": "injected fault", **META}, status_code=500)
    return {
        "items": [{"sku": s, "qty": random.randint(0, 100)} for s in ITEMS],
        "db_configured": DB_CONFIGURED,
        "ts": time.time(),
        **META,
    }


@app.get("/admin/fault")
async def get_fault():
    return {**FAULT, **META}


@app.post("/admin/fault")
async def set_fault(fail_rate: float = 0.0, latency_ms: int = 0):
    FAULT["fail_rate"] = max(0.0, min(fail_rate, 1.0))
    FAULT["latency_ms"] = max(0, min(latency_ms, 30000))
    log.info(json.dumps({"msg": "fault updated", **FAULT, **META}))
    return {**FAULT, **META}
