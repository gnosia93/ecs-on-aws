"""worker: SQS consumer.

핵심 패턴
1. Graceful shutdown: SIGTERM 수신 시 새 메시지 수신을 멈추고 처리 중인 배치를 끝낸 뒤 종료.
   (ECS는 SIGTERM -> stopTimeout(최대 120초) -> SIGKILL. Fargate Spot 회수도 동일)
2. Task scale-in protection: 배치 처리 중에는 ECS Agent API로 보호를 켜서
   Application Auto Scaling 의 scale-in 이나 배포로 인해 이 태스크가 선택되어 종료되지 않도록 한다.
   (protection 은 Spot 회수에는 효과가 없다 -> 1번 패턴이 함께 필요)
"""

import json
import os
import signal
import sys
import time
import urllib.error
import urllib.request

import boto3

QUEUE_URL = os.environ["QUEUE_URL"]
PROCESS_SECONDS = float(os.environ.get("PROCESS_SECONDS", "1"))
IGNORE_SIGTERM = os.environ.get("IGNORE_SIGTERM", "false").lower() == "true"
AGENT_URI = os.environ.get("ECS_AGENT_URI")

sqs = boto3.client("sqs")
stopping = False
protected = False


def log(msg, **kw):
    print(json.dumps({"ts": time.strftime("%H:%M:%S"), "msg": msg, **kw}), flush=True)


def on_sigterm(signum, frame):
    global stopping
    if IGNORE_SIGTERM:
        log("SIGTERM received but IGNORED (bad app simulation)")
        return
    log("SIGTERM received, draining current batch then exiting")
    stopping = True


signal.signal(signal.SIGTERM, on_sigterm)
signal.signal(signal.SIGINT, on_sigterm)


def set_protection(enabled: bool, minutes: int = 10):
    """PUT $ECS_AGENT_URI/task-protection/v1/state"""
    global protected
    if not AGENT_URI or protected == enabled:
        return
    body = {"ProtectionEnabled": enabled}
    if enabled:
        body["ExpiresInMinutes"] = minutes
    req = urllib.request.Request(
        f"{AGENT_URI}/task-protection/v1/state",
        data=json.dumps(body).encode(),
        method="PUT",
        headers={"Content-Type": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=3) as r:
            resp = json.loads(r.read())
        protected = enabled
        log("task protection updated", enabled=enabled, response=resp.get("protection"))
    except urllib.error.HTTPError as e:
        # 400 이면 본문에 원인이 들어 있다 (예: task role 에 ecs:UpdateTaskProtection 없음)
        log("task protection update failed", error=str(e), body=e.read().decode(errors="replace")[:500])
    except Exception as e:  # noqa: BLE001
        log("task protection update failed", error=str(e))


def main():
    log("worker started", queue=QUEUE_URL, process_seconds=PROCESS_SECONDS)
    idle_polls = 0
    while not stopping:
        resp = sqs.receive_message(
            QueueUrl=QUEUE_URL,
            MaxNumberOfMessages=10,
            WaitTimeSeconds=10,
            AttributeNames=["ApproximateReceiveCount"],
        )
        messages = resp.get("Messages", [])
        if not messages:
            idle_polls += 1
            if idle_polls >= 2:
                set_protection(False)  # 큐가 비면 보호 해제 -> scale-in 대상이 될 수 있음
            continue

        idle_polls = 0
        set_protection(True)
        for m in messages:
            time.sleep(PROCESS_SECONDS)  # 실제 작업 시뮬레이션
            sqs.delete_message(QueueUrl=QUEUE_URL, ReceiptHandle=m["ReceiptHandle"])
            log(
                "processed",
                message_id=m["MessageId"],
                receive_count=int(m["Attributes"]["ApproximateReceiveCount"]),
            )

    set_protection(False)
    log("worker exited gracefully")
    sys.exit(0)


if __name__ == "__main__":
    main()
