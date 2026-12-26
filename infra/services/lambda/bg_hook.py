"""ECS native blue/green lifecycle hook.

POST_TEST_TRAFFIC_SHIFT 단계에서 호출된다. 이 시점에는 test listener(:8080)가
green(신규) 리비전으로 향하고, production listener(:80)는 여전히 blue를 가리킨다.

test listener로 N회 요청을 보내 에러율이 임계치를 넘으면 FAILED를 반환하여
ECS가 production 트래픽 전환 없이 롤백하도록 한다.
"""

import json
import os
import time
import urllib.error
import urllib.request

TEST_URL = os.environ["TEST_URL"]
SAMPLES = int(os.environ.get("SAMPLES", "30"))
MAX_ERROR_RATIO = float(os.environ.get("MAX_ERROR_RATIO", "0.05"))


def _probe(path: str) -> tuple[int, str]:
    try:
        with urllib.request.urlopen(f"{TEST_URL}{path}", timeout=3) as r:
            return r.status, r.read().decode()  # 자르지 않는다: 잘린 JSON 은 파싱 불가
    except urllib.error.HTTPError as e:
        return e.code, str(e)
    except Exception as e:  # noqa: BLE001 - connection errors count as failures
        return 0, str(e)


def handler(event, context):
    print(json.dumps({"msg": "hook invoked", "event": event}, default=str))

    errors = 0
    versions = set()
    for _ in range(SAMPLES):
        status, body = _probe("/products")
        if status != 200:
            errors += 1
        else:
            try:
                versions.add(json.loads(body).get("version"))
            except Exception:  # noqa: BLE001
                pass
        time.sleep(0.2)

    ratio = errors / SAMPLES
    result = {
        "lifecycleStage": event.get("lifecycleStage"),
        "samples": SAMPLES,
        "errors": errors,
        "error_ratio": ratio,
        "observed_versions": sorted(v for v in versions if v),
    }
    print(json.dumps({"msg": "hook result", **result}))

    if ratio > MAX_ERROR_RATIO:
        return {"hookStatus": "FAILED"}
    return {"hookStatus": "SUCCEEDED"}
