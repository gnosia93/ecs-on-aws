#!/usr/bin/env python3
"""태스크 기동 구간별 소요 시간 출력.

  aws ecs describe-tasks --cluster $CLUSTER --tasks <arn...> | python3 scripts/task-timeline.py

구간
  provision : createdAt      -> pullStartedAt   (용량 확보, ENI 생성/attach)
  pull      : pullStartedAt  -> pullStoppedAt   (모든 컨테이너 이미지 pull)
  start     : pullStoppedAt  -> startedAt       (컨테이너 생성/시작, 사이드카 기동)
  total     : createdAt      -> startedAt
"""

import json
import statistics
import sys
from datetime import datetime


def ts(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return datetime.fromtimestamp(v)
    return datetime.fromisoformat(v)


def sec(a, b):
    if a is None or b is None:
        return None
    return (b - a).total_seconds()


tasks = json.load(sys.stdin).get("tasks", [])
rows = []
for t in tasks:
    c, ps, pe, st = (ts(t.get(k)) for k in ("createdAt", "pullStartedAt", "pullStoppedAt", "startedAt"))
    rows.append({
        "task": t["taskArn"].split("/")[-1][:12],
        "status": t.get("lastStatus"),
        "cp": t.get("capacityProviderName", "-"),
        "provision": sec(c, ps),
        "pull": sec(ps, pe),
        "start": sec(pe, st),
        "total": sec(c, st),
    })


def fmt(v):
    return f"{v:7.1f}" if v is not None else "      -"


print(f"{'task':12} {'status':9} {'cp':14} {'provision':>9} {'pull':>7} {'start':>7} {'total':>7}")
for r in rows:
    print(f"{r['task']:12} {r['status']:9} {r['cp']:14} {fmt(r['provision']):>9} {fmt(r['pull'])} {fmt(r['start'])} {fmt(r['total'])}")

for k in ("provision", "pull", "start", "total"):
    vals = [r[k] for r in rows if r[k] is not None]
    if vals:
        print(f"  {k:9} p50={statistics.median(vals):6.1f}s  max={max(vals):6.1f}s  (n={len(vals)})")
