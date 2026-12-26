"""inventory: internal service exposed only through Service Connect.

DB_PASSWORD 는 Secrets Manager 에서 execution role 로 주입된다. 값은 절대 로그/응답에 남기지 않는다.
"""

import asyncio
import json
import logging
import os
import random
import sys
import time

from fastapi import FastAPI

LATENCY_MS = int(os.environ.get("LATENCY_MS", "20"))
DB_CONFIGURED = bool(os.environ.get("DB_PASSWORD"))

logging.basicConfig(level=logging.INFO, stream=sys.stdout, format="%(message)s", force=True)
log = logging.getLogger("inventory")

app = FastAPI()
log.info(json.dumps({"msg": "startup", "db_configured": DB_CONFIGURED}))

ITEMS = ["keyboard", "mouse", "monitor", "dock", "headset"]


@app.get("/health")
async def health():
    return {"status": "ok", "db_configured": DB_CONFIGURED}


@app.get("/stock")
async def stock():
    await asyncio.sleep(LATENCY_MS / 1000)
    return {
        "items": [{"sku": s, "qty": random.randint(0, 100)} for s in ITEMS],
        "db_configured": DB_CONFIGURED,
        "ts": time.time(),
    }
