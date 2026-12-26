#!/usr/bin/env python3
"""Module 11.3: ECS API throttling 관찰.

aws CLI 를 프로세스로 여러 개 띄우면 프로세스 기동 비용 때문에 초당 몇 건밖에 못 보낸다.
그래서 boto3 클라이언트 하나를 스레드 여러 개로 공유해 실제로 token bucket 을 소진시킨다.

  python3 scripts/api-throttle.py --cluster ecs-ws --service api --calls 2000 --parallel 40 --mode none
  python3 scripts/api-throttle.py ... --mode adaptive

--mode none     : 재시도 없음 (max_attempts=1) -> ThrottlingException 이 그대로 실패로 보인다
--mode adaptive : 클라이언트 측 rate limiting + 지수 백오프 (max_attempts=10)
"""
import argparse
import collections
import concurrent.futures as cf
import threading
import time

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--cluster", required=True)
    p.add_argument("--service", default="api")
    p.add_argument("--calls", type=int, default=2000)
    p.add_argument("--parallel", type=int, default=40)
    p.add_argument("--mode", choices=["none", "adaptive"], default="none")
    a = p.parse_args()

    retries = {"max_attempts": 1, "mode": "standard"} if a.mode == "none" else {"max_attempts": 10, "mode": "adaptive"}
    ecs = boto3.client("ecs", config=Config(retries=retries, max_pool_connections=a.parallel))

    errors = collections.Counter()
    ok = 0
    lock = threading.Lock()
    per_sec = collections.Counter()
    start = time.time()

    def call(_):
        nonlocal ok
        try:
            ecs.describe_services(cluster=a.cluster, services=[a.service])
            with lock:
                ok += 1
                per_sec[int(time.time() - start)] += 1
        except ClientError as e:
            with lock:
                errors[e.response["Error"]["Code"]] += 1

    with cf.ThreadPoolExecutor(a.parallel) as ex:
        list(ex.map(call, range(a.calls)))

    elapsed = time.time() - start
    fail = sum(errors.values())
    print(f"  mode={a.mode} calls={a.calls} parallel={a.parallel}")
    print(f"  elapsed={elapsed:.1f}s  ok={ok}  fail={fail}  avg_rps={a.calls / elapsed:.0f}  ok_rps={ok / elapsed:.0f}")
    print(f"  error types: {dict(errors) if errors else '(none)'}")
    if per_sec:
        peak = max(per_sec.values())
        print(f"  성공 요청/초: peak={peak}  (초별: {[per_sec[i] for i in range(int(elapsed) + 1)][:20]} ...)")


if __name__ == "__main__":
    main()
