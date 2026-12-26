# Module 12. Service Connect 심화

## 목표

Module 2에서 Service Connect의 구조를 봤습니다. 이번에는 **장애 상황에서 Envoy가 어떻게 행동하는지**를 실험으로 확인합니다.

- 한 태스크만 망가졌을 때: **outlier detection**과 재시도
- 한 태스크만 느릴 때: **timeout 계층**(앱 → Envoy → ALB)의 정합성
- 호출이 AZ를 넘나드는 비율 (**cross-AZ 트래픽 비용**)
- inventory 배포 중 커넥션 draining

## 12.0 준비

inventory에는 **태스크별** 장애 주입 엔드포인트가 있습니다 (`app/inventory/main.py`). 상태는 프로세스 메모리에만 있어서 다른 태스크에 영향을 주지 않습니다.

```
GET  /admin/fault                              # 현재 설정 + taskId, az
POST /admin/fault?fail_rate=1.0                # 이 태스크만 장애 (latency_ms=8000 으로 지연 주입)
```

inventory를 3개로 늘리고 새 이미지로 배포합니다.

```bash
scripts/build-push.sh v1 inventory
aws ecs update-service --cluster $CLUSTER --service inventory --desired-count 3 --force-new-deployment >/dev/null
aws ecs wait services-stable --cluster $CLUSTER --services inventory

# (bash/zsh 배열 인덱스 차이를 피하려고 변수 두 개로 받는다)
INV_A=$(aws ecs list-tasks --cluster $CLUSTER --service-name inventory --query 'taskArns[0]' --output text)
INV_B=$(aws ecs list-tasks --cluster $CLUSTER --service-name inventory --query 'taskArns[1]' --output text)
echo "$INV_A $INV_B"
```

태스크 하나에 명령을 보내는 헬퍼를 정의합니다. ECS Exec는 `--command`를 **셸 없이** 실행하므로 따옴표, `&`, 파이프를 쓰지 마세요.

```bash
inv_exec() {  # inv_exec <task-arn> "<command>"
  aws ecs execute-command --cluster $CLUSTER --task "$1" --container inventory \
    --interactive --command "$2"
}
inv_exec "$INV_A" "curl -s localhost:8080/admin/fault"
```

## 12.1 한 태스크만 5xx: outlier detection

```bash
# 터미널 1: 부하 (5초 단위로 응답 코드 분포 출력)
python3 scripts/loadgen.py --url "$ALB/products" --concurrency 10 --duration 600

# 터미널 2: 3개 중 1개만 100% 실패
inv_exec "$INV_A" "curl -s -XPOST localhost:8080/admin/fault?fail_rate=1.0"
```

관찰할 것:
- 장애 직후 api의 503 비율은? 이론값(1/3 ≈ 33%)과 비교하세요.
- 시간이 지나면서 503 비율이 줄어드나요? 0이 되나요, 주기적으로 다시 튀나요?
- `aws logs tail /ecs/ecs-ws/service-connect --since 5m`에 outlier나 ejection 관련 흔적이 있나요?

❓ **해석해 보기**
1. 비율이 처음부터 33%보다 훨씬 낮다면 **재시도**가 일어나고 있다는 뜻입니다. 높게 시작해서 줄어든다면 **outlier detection**(실패한 호스트를 일정 시간 제외)이 동작하는 것입니다. 측정 결과는 어느 쪽인가요? 둘 다 아닌가요?
2. 망가진 태스크가 **ECS 입장에서는 healthy**합니다 (`/health`는 정상). ECS는 이 태스크를 교체하지 않습니다. 이 구간을 누가 보호하고 있나요? 아무도 보호하지 않는다면 무엇을 추가해야 할까요?

<details><summary>실측 결과 & 해설</summary>

- 실측: 503 비율이 장애 직후부터 2분 넘게 **약 33%로 일정**했습니다. 재시도도, ejection도 관찰되지 않았습니다.
- 이유: ECS 문서에 따르면 Service Connect의 outlier detection은 *"prior failed **connections**"*를 기준으로 합니다 (최근 30초에 연결 실패 5회 이상이면 30~300초 제외). 재시도도 *"connection that pass through the proxy and fail"*이 대상입니다.
  이 실험의 inventory는 연결은 정상으로 받고 **HTTP 500 응답**을 돌려줍니다. 그래서 프록시 입장에서는 실패한 연결이 아니라 보호 대상이 아닙니다.
- 보호가 적용되는 경우: 태스크가 죽었거나, 포트가 닫혔거나, 연결이 리셋되는 장애입니다. 같은 실험을 "프로세스 종료"로 바꿔 보세요.
- 따라서 "앱은 살아 있지만 5xx를 내는" 장애(이 실험, 실무에서는 DB 연결 고갈이나 의존성 장애)는 **앱 레벨에서 막아야** 합니다.
  - `/health`가 의존성 상태를 반영하도록 해서 ECS와 ALB가 교체하게 하기
  - 클라이언트(api)의 멱등 요청 재시도와 circuit breaker
  - 태스크별 에러율 알람

</details>
3. 재시도는 공짜가 아닙니다. 비멱등 요청(POST /orders)이 재시도되면 어떤 문제가 생길까요?

```bash
inv_exec "$INV_A" "curl -s -XPOST localhost:8080/admin/fault?fail_rate=0"
```

## 12.2 한 태스크만 느림: timeout 계층

`infra/services/services.tf`의 inventory Service Connect 설정은 `per_request_timeout_seconds = 5`입니다. api 앱의 httpx 클라이언트 timeout도 5초입니다 (`app/api/main.py`).

```bash
inv_exec "$INV_B" "curl -s -XPOST localhost:8080/admin/fault?latency_ms=8000"
python3 scripts/loadgen.py --url "$ALB/products" --concurrency 10 --duration 180 --timeout 15
```

관찰할 것:
- p99 지연이 얼마로 수렴하나요? 5초 근처라면 **누가** 먼저 끊었을까요? (응답 본문의 `detail`, Envoy 로그)
  - 힌트: `detail`에 `504 Gateway Timeout`이 있으면 httpx가 아니라 **Envoy가 응답한 504**를 받은 것입니다.
- 느린 호스트는 outlier detection 대상이 되나요? (timeout이 5xx로 집계되는지)

❓ **심화 질문**: timeout 계층을 설계해 보세요.

```
Client ──▶ ALB (idle 60s) ──▶ api (uvicorn) ──▶ httpx (5s) ──▶ Envoy (per-request 5s) ──▶ inventory
```

- 안쪽 timeout이 바깥보다 **짧아야** 하는 이유는?
- httpx와 Envoy가 **같은 5초**면 어떤 일이 생길까요? 어느 쪽 에러 메시지가 사용자에게 갈까요?
- 재시도까지 고려하면 "전체 예산(deadline)"은 어떻게 나눠야 할까요?

```bash
inv_exec "$INV_B" "curl -s -XPOST localhost:8080/admin/fault?latency_ms=0"
```

## 12.3 Cross-AZ 트래픽

api 응답에는 api 태스크의 AZ(`az`)와 inventory 태스크의 AZ(`inventory.az`)가 모두 들어 있습니다.

```bash
for i in $(seq 1 200); do curl -s $ALB/products | jq -r '"\(.az) -> \(.inventory.az)"'; done | sort | uniq -c
```

❓ **생각해보기**
1. 같은 AZ 호출 비율은 몇 %인가요? AZ 2개, 태스크가 고르게 분산되어 있고 Envoy가 AZ를 고려하지 않는다면 이론상 50%입니다.
2. AZ 간 데이터 전송은 GB당 과금됩니다. 서비스 간 호출이 초당 수천 건이고 응답이 수십 KB라면 월 비용은 어느 정도일까요? 직접 계산해 보세요.
3. 같은 AZ 우선 라우팅은 비용을 줄이지만 **AZ 간 불균형**(한 AZ의 inventory가 적을 때 과부하)을 만들 수 있습니다. 어떤 조건에서 쓸 만할까요?

## 12.4 배포 중 draining

```bash
python3 scripts/loadgen.py --url "$ALB/products" --concurrency 20 --duration 300 &
aws ecs update-service --cluster $CLUSTER --service inventory --force-new-deployment >/dev/null
aws ecs wait services-stable --cluster $CLUSTER --services inventory
```

- 배포 중에 5xx가 발생했나요? 몇 건이었나요?
- 종료되는 inventory 태스크로 가던 커넥션은 언제 끊기나요? Service Connect에는 `deregistration_delay` 같은 설정이 없습니다. 무엇이 그 역할을 할까요? (Envoy의 endpoint 갱신, 앱의 graceful shutdown 20초)

## 12.5 더 나아가기

- **TLS**: Service Connect는 AWS Private CA와 연동해 서비스 간 TLS를 자동화할 수 있습니다. 인증서 발급 비용과 Private CA 모드(short-lived)를 확인하세요.
- **`ingressPortOverride`**: 서버 측 Envoy가 받는 포트를 바꿀 수 있습니다. Security Group 규칙(Module 8 시나리오 7)은 어떻게 바뀌어야 할까요?
- **`timeout.idle_timeout_seconds`**: 스트리밍, gRPC, long polling에서 중요합니다.

## 12.6 원복

```bash
aws ecs update-service --cluster $CLUSTER --service inventory --desired-count 2 >/dev/null
```

## ✅ 체크포인트

- [ ] 한 태스크만 망가졌을 때 api 에러율이 시간에 따라 어떻게 변하는지 측정하고 해석했다.
- [ ] timeout 계층에서 누가 먼저 끊는지 확인했다.
- [ ] 서비스 간 호출의 cross-AZ 비율을 측정했다.

---
➡️ 다음: [Module 13. 멀티 리전 & 크로스 계정](13-multi-region.md)
