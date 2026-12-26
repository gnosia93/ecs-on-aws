#!/usr/bin/env python3
"""의존성 없는 간단한 HTTP 부하 생성기.

예)
  python3 scripts/loadgen.py --url "$ALB/products" --concurrency 20 --duration 60
  python3 scripts/loadgen.py --url "$ALB/burn?ms=150" --concurrency 40 --duration 600
"""

import argparse
import collections
import threading
import time
import urllib.error
import urllib.request

parser = argparse.ArgumentParser()
parser.add_argument("--url", required=True)
parser.add_argument("--concurrency", type=int, default=10)
parser.add_argument("--duration", type=int, default=60, help="seconds")
parser.add_argument("--timeout", type=float, default=5)
args = parser.parse_args()

stats = collections.Counter()
lat = []
lock = threading.Lock()
deadline = time.time() + args.duration


def worker():
    while time.time() < deadline:
        t = time.perf_counter()
        try:
            with urllib.request.urlopen(args.url, timeout=args.timeout) as r:
                code = r.status
                r.read()
        except urllib.error.HTTPError as e:
            code = e.code
        except Exception:  # noqa: BLE001
            code = "conn_err"
        with lock:
            stats[code] += 1
            lat.append((time.perf_counter() - t) * 1000)


def reporter():
    last = 0
    while time.time() < deadline:
        time.sleep(5)
        with lock:
            total = sum(stats.values())
            window = sorted(lat[last:])
            last = len(lat)
            snap = dict(stats)
        p50 = window[len(window) // 2] if window else 0
        p99 = window[int(len(window) * 0.99)] if window else 0
        print(f"[{time.strftime('%H:%M:%S')}] total={total} rps={len(window) / 5:.0f} "
              f"p50={p50:.0f}ms p99={p99:.0f}ms codes={snap}", flush=True)


threads = [threading.Thread(target=worker, daemon=True) for _ in range(args.concurrency)]
for th in threads:
    th.start()
reporter()
for th in threads:
    th.join()
print("done:", dict(stats))
