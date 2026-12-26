# Module 8. GameDay: 장애 분석

## 규칙

1. `scenarios/break.sh <N>`으로 장애를 주입합니다. **스크립트 내용은 먼저 읽지 마세요.** 각 시나리오는 "누군가 한 변경"으로 위장되어 있습니다.
2. 증상을 관찰하고, 아래 **조사 도구**로 근본 원인을 찾습니다.
3. 원인을 설명할 수 있게 되면 `<details>`를 열어 답을 확인합니다.
4. `scenarios/reset.sh`로 복구합니다. Terraform이 drift를 되돌립니다.
5. **재발 방지책**을 팀별로 토론합니다.

> 사전 조건: Module 2까지 완료하고, `api_deployment_strategy = "ROLLING"`, `enable_hardening = false` 상태여야 합니다.
> 시나리오 5는 EC2 Capacity Provider를 사용합니다.

## 조사 도구 모음

```bash
source scripts/env.sh

# 서비스 이벤트 (가장 먼저 보는 곳)
aws ecs describe-services --cluster $CLUSTER --services <svc> \
  --query 'services[0].events[:10].[createdAt,message]' --output text

# 배포 상태 (rolloutState, failedTasks)
aws ecs describe-services --cluster $CLUSTER --services <svc> --query 'services[0].deployments'

# 중지된 태스크의 사인 (STOPPED 태스크는 잠시 동안만 조회 가능)
aws ecs list-tasks --cluster $CLUSTER --service-name <svc> --desired-status STOPPED --query 'taskArns[:5]' --output text \
  | xargs -n1 aws ecs describe-tasks --cluster $CLUSTER --query 'tasks[0].{stopCode:stopCode,reason:stoppedReason,containers:containers[].{n:name,exit:exitCode,reason:reason}}' --tasks

# ALB 타겟 상태
aws elbv2 describe-target-health --target-group-arn <tg-arn> \
  --query 'TargetHealthDescriptions[].[Target.Id,TargetHealth.State,TargetHealth.Reason,TargetHealth.Description]' --output text

# 로그
aws logs tail /ecs/ecs-ws/<svc> --since 10m
aws logs tail /ecs/ecs-ws/service-connect --since 10m
```

> 💡 운영 환경이라면 EventBridge의 **ECS Task State Change / Service Action / Deployment State Change** 이벤트를 로그 그룹이나 알림 채널로 보내 두세요. STOPPED 태스크 정보는 오래 남지 않습니다.

---

## Scenario 1. "새 버전 배포"

```bash
scenarios/break.sh 1
```

**증상 관찰**: api 서비스의 deployments와 events, 그리고 STOPPED 태스크의 `stoppedReason`을 확인하세요. 사용자 트래픽(`curl $ALB/products`)은 영향을 받았나요?

<details><summary>원인 & 해설</summary>

- 존재하지 않는 이미지 태그(`v1-hotfix`)로 태스크 정의 리비전이 배포되었습니다.
- 태스크는 `PENDING` 단계에서 `CannotPullContainerError`로 실패합니다 (`stopCode: TaskFailedToStart`).
- `minimumHealthyPercent=100`이므로 **기존 태스크는 그대로** 트래픽을 처리합니다. 그래서 사용자 영향은 없습니다.
- 실패한 태스크 수가 circuit breaker 임계값에 도달하면 deployment가 `FAILED`가 되고, `rollback=true`라 이전 리비전으로 돌아갑니다.
- ⏱️ **생각보다 오래 걸립니다.** 실측으로는 롤백까지 **약 15분**이 걸렸습니다.
  - 태스크마다 manifest 조회를 7번 재시도한 뒤에야 실패로 확정됩니다.
  - 반복 실패가 생기면 ECS는 태스크 실행 간격을 늘립니다. 이벤트에 `has started 1 tasks`가 약 2분 간격으로 찍힙니다.
  - 기본 임계값(`BOUNDED_PERCENT` 50%, 최소 3)에 도달하려면 실패한 태스크가 3개 나와야 합니다.
  - 그동안 `describe-service-deployments`의 `deploymentCircuitBreaker.failureCount`는 0에 머물러 있을 수 있습니다.
  - 더 빨리 끊으려면 circuit breaker의 `thresholdConfiguration={type=COUNT,value=1}`이나 `resetOnHealthyTask=false`를 검토하세요. 근본적인 해결은 아래의 digest 기반 배포입니다.

**재발 방지**
- 파이프라인에서 push한 이미지의 **digest**로 태스크 정의를 만듭니다 (태그 오타가 원천적으로 불가능).
- EventBridge `SERVICE_DEPLOYMENT_FAILED` 이벤트로 알림을 보냅니다.

</details>

---

## Scenario 2. "보안팀의 IAM 정리 작업"

```bash
scenarios/break.sh 2
```

**증상 관찰**: inventory 서비스의 새 태스크가 왜 시작되지 않나요? **기존** inventory 태스크는 어떤 상태인가요? `curl $ALB/products`는 되나요?

<details><summary>원인 & 해설</summary>

- Execution Role에서 `secretsmanager:GetSecretValue` 인라인 정책이 삭제되었습니다.
- 새 태스크는 `ResourceInitializationError: unable to pull secrets or registry auth ... AccessDeniedException`으로 실패합니다.
- **핵심 인사이트**: 시크릿은 태스크 *시작 시점*에만 조회합니다. 그래서 기존 태스크는 계속 정상 동작합니다. 장애는 **다음 배포, 스케일아웃, 태스크 교체 때 터지는 잠복 장애**입니다. IAM 변경 시점과 장애 시점이 몇 시간에서 며칠 차이 날 수 있어서 원인을 추적하기 어렵습니다.
- circuit breaker가 롤백해도 이전 리비전 역시 같은 Execution Role을 쓰므로 실패합니다. 롤백으로는 해결되지 않습니다.

**재발 방지**
- IAM은 IaC로만 변경 + IAM Access Analyzer 정책 검증
- CloudTrail `DeleteRolePolicy` 이벤트 알림
- 정기적인 "카나리 재시작"으로 잠복 장애를 조기 발견

</details>

---

## Scenario 3. "플랫폼팀의 헬스체크 표준화 작업"

```bash
scenarios/break.sh 3
```

**증상 관찰**: 5분 정도 관찰하세요. api 태스크 수, 태스크 ID, ALB 타겟 상태가 어떻게 변하나요? **사용자 요청은 실패하나요?** 컨테이너 헬스체크 상태는?

<details><summary>원인 & 해설</summary>

- Target Group 헬스체크 경로가 `/healthz`(404)로 바뀌었습니다. `TargetHealth.Reason = Target.ResponseCodeMismatch`
- ECS는 ELB 헬스체크에 실패한 태스크를 교체합니다. stoppedReason은 `Task failed ELB health checks in (target-group ...)`입니다. 새 태스크도 똑같이 실패하므로 **무한 교체(churn)**가 일어납니다.
- 컨테이너 헬스체크(`/health`)는 정상(`HEALTHY`)입니다. **어느 쪽 헬스체크가 실패했는지** stoppedReason으로 구분할 수 있어야 합니다.
- **사용자 요청이 대부분 성공한다면?** ALB는 타겟 그룹의 **모든 타겟이 unhealthy이면 fail-open**해서 모든 타겟으로 라우팅합니다. 장애가 "조용히" 진행되는 이유입니다.
- circuit breaker는 **배포 중에만** 동작하므로 이 churn을 멈추지 못합니다.

**재발 방지**
- 헬스체크 설정은 IaC로 관리하고 drift detection을 켭니다.
- `UnHealthyHostCount`, 서비스의 태스크 교체 빈도(Task State Change 이벤트 수)에 알람을 겁니다.

</details>

---

## Scenario 4. "비용 최적화: 컨테이너 메모리 하드 리밋"

```bash
scenarios/break.sh 4
# 배포 완료 후 스크립트가 안내하는 /leak 트래픽 실행
```

**증상 관찰**: STOPPED 태스크의 컨테이너 `exitCode`와 `reason`, Container Insights의 컨테이너 메모리 그래프를 보세요.

<details><summary>원인 & 해설</summary>

- 태스크 메모리는 1024 MiB 그대로지만, 컨테이너 레벨 **`memory`(hard limit) = 256 MiB**가 설정되었습니다.
- 컨테이너가 256 MiB를 넘으면 cgroup OOM killer가 종료시킵니다 → `exitCode: 137`, `reason: OutOfMemoryError: Container killed due to memory usage`
- **exit 137 = SIGKILL**입니다. OOM 말고도 **stopTimeout 초과**(Scenario 6)에서도 같은 코드가 나옵니다. `reason` 필드로 둘을 구분합니다.
- `memory`(hard)와 `memoryReservation`(soft)의 차이: soft는 스케줄링(EC2 배치) 기준이고, hard는 넘으면 kill되는 상한입니다. Fargate에서는 태스크 레벨 메모리가 실제 상한입니다.

**재발 방지**
- 컨테이너 메모리 사용률(`ContainerMemoryUtilization`)의 p99를 근거로 사이징합니다.
- OOM 종료 이벤트 알람
- Python/JVM 등 런타임의 메모리 상한 설정을 cgroup 리밋과 맞춥니다.

</details>

---

## Scenario 5. "배치 팀의 대용량 작업"

```bash
scenarios/break.sh 5
```

**증상 관찰**: 태스크의 `lastStatus`, ASG desired capacity, `CapacityProviderReservation` 메트릭을 10분 정도 관찰하세요. ASG는 몇 대까지 늘어나나요? 태스크는 결국 어떻게 되나요?

<details><summary>원인 & 해설</summary>

- 태스크는 **4 vCPU / 16 GiB**를 요구하는데, ASG 인스턴스 타입(`m6i.large`: 2 vCPU / 8 GiB)에는 **절대 들어갈 수 없습니다.**
- 태스크는 `PROVISIONING`에 머뭅니다. CAS는 "배치 대기 중인 태스크가 있다"고 보고 scale-out을 시도할 수 있지만, 새 인스턴스에도 들어가지 않습니다.
  → ASG가 늘어난 대수, 태스크가 최종적으로 어떤 `stoppedReason`으로 끝나는지 **직접 관찰한 결과를 기록**하고 팀끼리 비교하세요.
  - 참고 실측: CAS가 약 1.5분 만에 ASG를 **0 → 2대**로 늘렸고, 그 뒤로는 더 늘리지 않았습니다. 태스크는 13분 넘게 `PROVISIONING`에 머물렀습니다. **아무것도 실행하지 못하는 인스턴스 2대의 비용**만 계속 나갑니다.
- 핵심: CAS는 **ASG의 인스턴스 타입이 태스크를 수용할 수 있다는 전제**로 동작합니다. 태스크 사이즈와 인스턴스 타입의 정합성은 사람이 보장해야 합니다.

**재발 방지**
- 큰 태스크용 Capacity Provider(큰 인스턴스 타입 ASG)를 따로 둡니다.
- 서비스 쿼터와 ASG `max_size`로 비용 폭주를 막습니다.
- PROVISIONING 상태에 오래 머무는 태스크에 알람을 겁니다.

</details>

---

## Scenario 6. "worker 신규 버전 배포"

```bash
scenarios/break.sh 6
# 스크립트 안내대로: 주문 300개 투입 → 20초 후 worker 태스크 하나를 stop-task (Spot 회수 시뮬레이션)
```

**증상 관찰**
- stop-task 후 태스크가 STOPPED가 되기까지 걸린 시간은?
- STOPPED 태스크의 컨테이너 `exitCode`는?
- `aws logs tail /ecs/ecs-ws/worker --since 10m | grep -E 'SIGTERM|receive_count": [2-9]'`
- 몇 분 뒤 DLQ의 메시지 수(`aws sqs get-queue-attributes --queue-url $DLQ_URL --attribute-names ApproximateNumberOfMessages`)

<details><summary>원인 & 해설</summary>

- 새 리비전에서 `IGNORE_SIGTERM=true`, 즉 앱이 SIGTERM을 무시합니다. 실제로는 **shell form `CMD`**, 시그널을 전달하지 않는 래퍼 스크립트, 핸들러 누락이 흔한 원인입니다.
- ECS는 SIGTERM 후 `stopTimeout`(120초)을 기다린 뒤 SIGKILL을 보냅니다 → **exit 137**, 종료까지 약 120초
- 처리 도중 죽은 배치의 메시지는 삭제되지 않았으므로 visibility timeout(60초) 뒤 다시 보입니다 → `receive_count >= 2` (**중복 처리**)
- 이런 일이 반복되면 `maxReceiveCount=3`을 넘어 DLQ로 이동합니다.
- **Task Protection은 이 상황을 막지 못합니다.** `stop-task`와 Spot 회수는 protection과 무관하게 SIGTERM을 보냅니다.

**재발 방지**
- SIGTERM 처리 통합 테스트: 컨테이너를 띄우고 `docker stop` 후 exit code와 소요 시간을 검증합니다.
- `initProcessEnabled = true`(tini)로 PID 1 시그널 문제를 줄입니다.
- 컨슈머는 **멱등성**을 갖추고, 처리 시간에 맞게 visibility timeout을 설정합니다.

</details>

---

## Scenario 7. "네트워크팀의 보안그룹 감사"

```bash
scenarios/break.sh 7
```

**증상 관찰**: `curl -s -w '\n%{http_code} %{time_total}s\n' $ALB/products`의 응답 코드와 소요 시간은? api 태스크는 healthy인가요? ALB 타겟은?

<details><summary>원인 & 해설</summary>

- inventory Security Group의 ingress 규칙(api SG → 8080)이 삭제되었습니다.
- api의 Envoy가 inventory 태스크로 연결하지 못해 **503**을 반환합니다 (`upstream connect error ...`). api 앱은 이걸 받아 503을 응답합니다.
- **api 헬스체크(`/health`)는 의존성을 확인하지 않으므로 정상**입니다. ALB와 ECS 모두 "정상"으로 보는데 사용자는 실패합니다.
  - ❓ 그렇다면 헬스체크가 inventory까지 확인하게(deep health check) 해야 할까요? 그러면 inventory 장애 때 **api 전체가 ALB에서 빠지는 연쇄 장애**가 생깁니다. 트레이드오프를 토론하세요.
- 조사 경로: api 태스크에 Exec → `curl -v inventory:8080/stock` → Envoy 응답 확인 → `/ecs/ecs-ws/service-connect` 로그 → Security Group 규칙 → (필요하면) VPC Reachability Analyzer
- Service Connect 메트릭(`AWS/ECS`, `DiscoveryName=inventory`)의 5xx나 연결 실패 지표도 확인해 보세요.

**재발 방지**
- SG 변경은 IaC로만 + AWS Config 규칙 / Firewall Manager
- 서비스 간 SLO 알람 (Service Connect 메트릭 기반)

</details>

---

## 복구

```bash
scenarios/reset.sh
```

## 회고 질문

1. 7개 시나리오 중 **circuit breaker가 막아준 것**은 몇 개인가요? alarm 기반 롤백이었다면?
2. 사용자 영향이 없었는데도 위험했던 시나리오는 무엇인가요? (잠복 장애, 조용한 churn)
3. 각 시나리오를 **10분 안에** 발견하려면 어떤 알람이나 이벤트 규칙이 필요한가요? 팀별로 목록을 만들어 보세요.

---
➡️ 다음: [Module 9. 태스크 기동 성능 & SOCI](09-startup-performance.md) (심화 코스) 또는 [정리](99-cleanup.md)
