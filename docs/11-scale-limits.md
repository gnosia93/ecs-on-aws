# Module 11. 규모와 한계

## 목표

- 태스크 수백 개 규모에서 먼저 부딪히는 **세 가지 벽**을 직접 재현합니다.
  1. **서브넷 IP 고갈**: awsvpc는 태스크당 IP 1개, 배포 중에는 2배
  2. **API throttling**: 폴링 기반 운영 도구와 스크립트의 한계
  3. **기동 속도와 배포 동시성**: `maximumPercent`가 대량 배포 시간에 주는 영향
- 서비스 쿼터를 읽고, 한계에 가까워지기 **전에** 감지하는 방법을 설계합니다.

> 💰 burst 실험은 Fargate 태스크(0.25 vCPU)를 수십 개 띄웁니다. 실험이 끝나면 바로 `burst-down`을 실행하세요.

## 11.1 쿼터 확인

```bash
source scripts/env.sh
aws service-quotas list-service-quotas --service-code ecs \
  --query 'Quotas[].[QuotaName,Value]' --output table
aws service-quotas list-service-quotas --service-code fargate \
  --query 'Quotas[].[QuotaName,Value]' --output table
```

이 워크샵과 관련 깊은 항목: 서비스당 태스크 수, 클러스터당 서비스 수, **Fargate On-Demand / Spot vCPU**, 리전별 Fargate 태스크 기동 속도.
값은 계정마다 다르고 조정 가능한 항목도 있습니다. 표를 저장해 두고 아래 실험 결과와 비교하세요.

## 11.2 서브넷 IP 고갈

```bash
scripts/scale-lab.sh ip-up 20      # /28 (사용 가능 IP 11개) 서브넷에 desired=20 서비스
scripts/watch-service.sh ip-lab
```

관찰할 것:
- running이 몇 개에서 멈추나요? 11개가 아니라면 무엇이 IP를 더 쓰고 있을까요?
- 서비스 이벤트와 STOPPED 태스크의 `stoppedReason`에는 어떤 메시지가 남나요?
- `aws ec2 describe-subnets --filters Name=tag:Name,Values=${CLUSTER}-ip-lab --query 'Subnets[0].AvailableIpAddressCount'`

🧪 **이어서**: 이 상태에서 desired를 8로 줄여 안정화한 뒤 `force-new-deployment`를 해 보세요.

```bash
aws ecs update-service --cluster $CLUSTER --service ip-lab --desired-count 8 >/dev/null
aws ecs wait services-stable --cluster $CLUSTER --services ip-lab
aws ecs update-service --cluster $CLUSTER --service ip-lab --force-new-deployment >/dev/null
scripts/watch-service.sh ip-lab
```

❓ **생각해보기**
1. 태스크 8개 + `maximumPercent=200`이면 배포 중에는 IP가 최대 16개 필요합니다. 배포는 실패하나요, 느려지나요? ECS는 어떻게 대응하나요?
2. Blue/Green(Module 6)에서는 green 태스크 전체가 **동시에** 떠야 합니다. 같은 서브넷에서 IP는 몇 개가 필요할까요?
3. 운영에서 IP 고갈을 막는 방법을 비교해 보세요.
   - 서브넷을 크게 잡기 (Module 1의 `/20`)
   - VPC에 secondary CIDR 추가 (예: `100.64.0.0/10` 대역)
   - EC2라면 ENI trunking
   - `AvailableIpAddressCount`에 CloudWatch 알람 (커스텀 메트릭 또는 VPC IPAM)

```bash
scripts/scale-lab.sh ip-down
```

## 11.3 API throttling

ECS API는 **계정 + 리전 단위**로 요청 속도가 제한됩니다 (token bucket). 운영 스크립트, 대시보드, CI가 모두 같은 버킷을 나눠 씁니다.

```bash
scripts/scale-lab.sh throttle 2000 40
```

스크립트(`scripts/api-throttle.py`)는 boto3 클라이언트 하나를 스레드 40개가 공유하면서 같은 부하를 두 번 보냅니다. boto3가 없으면 임시 venv를 만들어 설치합니다.
1. `max_attempts=1`: SDK 재시도 없이 보냅니다. throttling이 그대로 실패(`ThrottlingException`)로 드러납니다.
2. `mode=adaptive`: 클라이언트 측 rate limiting과 지수 백오프를 씁니다. 실패는 줄어드는 대신 시간이 늘어납니다.

> 💡 왜 `aws` CLI를 병렬로 돌리지 않을까요? CLI는 호출마다 Python 프로세스를 새로 띄우기 때문에 작은 인스턴스에서는 **초당 몇 건**밖에 보내지 못합니다. 그러면 한도에 닿지도 않습니다. "throttling이 안 걸리니 괜찮다"는 결론이 측정 도구의 한계일 수 있다는 점도 이 실험의 교훈입니다.

❓ **심화 질문**
1. throttling이 걸린 **동안** 다른 사람이 `aws ecs update-service`로 배포하면 어떻게 될까요? ECS 내부(스케줄러, Application Auto Scaling)도 같은 한도를 쓸까요?
2. 1,000개 태스크의 상태를 1분마다 `describe-tasks`로 폴링하는 모니터링 도구가 있다고 해 봅시다. `describe-tasks`는 호출당 최대 100개라서 분당 10회 + `list-tasks` 페이지네이션이 필요합니다. 클러스터가 10개라면? **EventBridge의 Task State Change 이벤트**로 바꾸면 무엇이 달라지나요?
3. Terraform `plan`도 리소스마다 Describe API를 호출합니다. 서비스 200개짜리 스택에서 `-parallelism`과 throttling은 어떤 관계가 있을까요?

## 11.4 대량 기동 속도와 배포 동시성

```bash
scripts/scale-lab.sh burst-up 50 200     # 0 -> 50 tasks, maximumPercent=200
```

`t=+Ns running=..`의 증가 곡선을 기록하세요. 직선인가요, 계단형인가요? 초반에 빠르다가 느려지나요?

```bash
scripts/scale-lab.sh burst-redeploy 200  # 50개 전체 교체 (최대 100개 동시)
scripts/scale-lab.sh burst-redeploy 110  # 한 번에 최대 5개 추가
```

| maximumPercent | 50개 교체 시간 | 배포 중 최대 태스크 수 | 배포 중 최대 IP 사용 |
| --- | --- | --- | --- |
| 200 | | | |
| 110 | | | |

> 📏 참고 실측치: 50개를 `maximumPercent=200`으로 교체하는 데 **229초**, 10개를 `110`으로 교체하는 데 **1389초**가 걸렸습니다. 110에서는 동시 태스크가 최대 11개, 즉 한 번에 1개씩만 교체됩니다. 태스크 수가 5배 적은데도 6배 느렸습니다.

❓ **생각해보기**
1. `maximumPercent=200`이 항상 빠를까요? Fargate 기동 속도 한도에 걸리면 두 설정의 차이는 어떻게 될까요?
2. 서비스 50개를 **동시에** 배포하는 "전사 배포의 날"에는 어떤 한도에 먼저 부딪힐까요? (Fargate 기동 속도, vCPU 쿼터, IP, ECR pull 대역폭, API rate)
3. 배포 순서를 조절하는 오케스트레이션(배치 단위 배포, 서비스별 `maximumPercent` 차등)은 어디에 구현해야 할까요?

```bash
scripts/scale-lab.sh burst-down
```

## 11.5 정리: 한계에 가까워지기 전에 알기

| 한계 | 선행 지표 | 감지 방법 |
| --- | --- | --- |
| 서브넷 IP | `AvailableIpAddressCount` | IPAM, 커스텀 메트릭 알람 |
| Fargate vCPU 쿼터 | 현재 사용량 / 쿼터 | Service Quotas + CloudWatch usage 메트릭 (`AWS/Usage`) 알람 |
| API throttling | `ThrottlingException` 비율 | CloudTrail `errorCode`, SDK 메트릭 |
| CAS 최대치 | ASG desired == max | ASG 메트릭 알람 |
| 배포 정체 | PROVISIONING에 오래 머무는 태스크 | EventBridge 이벤트 → 지속 시간 측정 |

## ✅ 체크포인트

- [ ] /28 서브넷에서 IP 고갈 증상과 메시지를 확인했다.
- [ ] throttling 상황에서 재시도 모드에 따른 차이를 측정했다.
- [ ] `maximumPercent`에 따른 대량 배포 시간 차이를 측정했다.

---
➡️ 다음: [Module 12. Service Connect 심화](12-service-connect-deep-dive.md)
