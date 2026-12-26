# Module 1. Foundation 배포 & 클러스터 해부 (Level 300)

## 목표

- 모든 Lab이 공유하는 네트워크, 클러스터, 용량 공급자(Capacity Provider)를 배포합니다.
- 태스크가 **어떤 경로로** 이미지를 받고 로그를 보내고 시크릿을 가져오는지 이해합니다.
- **Cluster Auto Scaling(CAS)**이 ASG를 어떻게 조절하는지 공식 수준에서 이해합니다.

## 1.1 배포

```bash
cd infra/foundation
cp terraform.tfvars.example terraform.tfvars
# 필요하면 allowed_ingress_cidrs 를 내 IP/32 로 바꾼다
#   curl -s https://checkip.amazonaws.com
terraform init
terraform apply
```

배포에는 약 5–7분이 걸립니다. 기다리는 동안 아래 Deep Dive를 읽으세요.

## 1.2 🔍 Deep Dive: 태스크의 네트워크 경로

이 워크샵의 태스크는 모두 **private subnet + `awsvpc` 네트워크 모드**로 실행됩니다. 태스크마다 ENI와 private IP를 하나씩 받습니다.

| 트래픽 | 대상 | 경로 (`enable_vpc_endpoints=true`) |
| --- | --- | --- |
| 이미지 manifest / 인증 | ECR API, ECR DKR | Interface Endpoint |
| 이미지 **레이어** | S3 (ECR이 내부적으로 S3에 레이어 저장) | **S3 Gateway Endpoint** ← 자주 빠뜨리는 부분 |
| 컨테이너 로그 | CloudWatch Logs | Interface Endpoint |
| 시크릿 주입 | Secrets Manager | Interface Endpoint |
| ECS Exec | SSM Messages | Interface Endpoint |
| Public ECR 이미지 (fluent-bit, busybox) | public.ecr.aws | NAT Gateway |

❓ **생각해보기**
1. NAT Gateway를 없애고 Endpoint만 남기면 이 워크샵에서 무엇이 깨질까요? (힌트: `public.ecr.aws`, 그리고 ECS 컨트롤 플레인과 통신하는 EC2 인스턴스의 ECS Agent)
2. EC2 Capacity Provider까지 완전히 폐쇄망으로 만들려면 어떤 Endpoint가 더 필요할까요? (`ecs`, `ecs-agent`, `ecs-telemetry`)
3. Private subnet을 `/20`으로 잡은 이유는 무엇일까요? `awsvpc`에서 태스크 1개는 IP 1개를 씁니다. Blue/Green 배포 중에는 IP가 **2배** 필요하다는 점도 같이 생각해 보세요.

## 1.3 클러스터 확인

```bash
source ../../scripts/env.sh

aws ecs describe-clusters --clusters "$CLUSTER" \
  --include SETTINGS CONFIGURATIONS ATTACHMENTS \
  --query 'clusters[0].{settings:settings,exec:configuration.executeCommandConfiguration,cp:capacityProviders,default:defaultCapacityProviderStrategy,sc:serviceConnectDefaults}'
```

확인할 포인트:
- `containerInsights = enhanced`: 태스크·컨테이너 단위 메트릭을 수집합니다 (Module 5).
- `executeCommandConfiguration`: ECS Exec 세션을 **KMS로 암호화**하고 세션 로그를 CloudWatch Logs에 남깁니다 (`logging = OVERRIDE`).
- `serviceConnectDefaults`: 서비스에서 namespace를 따로 지정하지 않으면 이 Cloud Map namespace를 씁니다.

## 1.4 🔍 Deep Dive: Capacity Provider & Cluster Auto Scaling

```bash
aws ecs describe-capacity-providers --capacity-providers "$EC2_CP" \
  --query 'capacityProviders[0].autoScalingGroupProvider'
aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names "$ASG" \
  --query 'AutoScalingGroups[0].{min:MinSize,max:MaxSize,desired:DesiredCapacity,protect:NewInstancesProtectedFromScaleIn}'
```

### CAS는 어떻게 결정하는가

ECS는 Capacity Provider마다 **`CapacityProviderReservation`** 메트릭(네임스페이스 `AWS/ECS/ManagedScaling`)을 1분마다 발행하고,
ASG에 **target tracking 정책**(`ECSManagedAutoScalingPolicy-*`)을 붙여 이 값을 `target_capacity`로 유지합니다.

```
CapacityProviderReservation = M / N × 100

  N = 현재 ASG 안에서 실행 중인 인스턴스 수
  M = (현재 실행 중인 태스크 + PROVISIONING 상태 태스크)를 모두 배치하는 데 필요하다고 ECS가 계산한 인스턴스 수
```

| 상황 | M | N | Reservation | 결과 (target=100) |
| --- | --- | --- | --- | --- |
| 인스턴스 0대, 태스크 PROVISIONING | ≥1 | 0 | 200 (특수값) | scale-out |
| 3대 모두 가득 참, 대기 태스크 있음 | 5 | 3 | 167 | scale-out |
| 3대 중 1대 비어 있음 | 2 | 3 | 67 | scale-in (비어 있는 인스턴스만) |
| 딱 맞음 | 3 | 3 | 100 | 유지 |

- `target_capacity < 100`(예: 80)이면 **항상 여유 인스턴스(headroom)**를 유지해서, 태스크 스케일아웃 때 인스턴스 부팅 시간(1–3분)을 기다리지 않습니다.
- `managed_termination_protection = ENABLED`: **태스크(데몬 제외)가 있는 인스턴스는 scale-in으로 종료되지 않습니다.** 그래서 ASG에 `protect_from_scale_in = true`가 필요합니다.
- `managed_draining = ENABLED`: ASG가 인스턴스를 종료할 때(scale-in, 인스턴스 리프레시, AZ 리밸런싱) ECS가 인스턴스를 먼저 `DRAINING`으로 바꾸고 태스크를 다른 곳으로 옮깁니다.

```bash
# 아직 태스크가 없으므로 인스턴스 0대가 정상
aws cloudwatch get-metric-statistics --namespace AWS/ECS/ManagedScaling \
  --metric-name CapacityProviderReservation \
  --dimensions Name=ClusterName,Value=$CLUSTER Name=CapacityProviderName,Value=$EC2_CP \
  --start-time "$(date -u -v-15M +%FT%TZ 2>/dev/null || date -u -d '-15 min' +%FT%TZ)" \
  --end-time "$(date -u +%FT%TZ)" --period 60 --statistics Maximum \
  --query 'sort_by(Datapoints,&Timestamp)[].Maximum'
```

❓ **생각해보기**: CAS가 M을 계산할 때는 **태스크 정의의 CPU/메모리/포트/ENI 요구사항, 그리고 서비스의 placement constraint**를 봅니다.
ASG에 여러 인스턴스 타입(MixedInstancesPolicy)을 섞으면 이 계산은 어떻게 될까요? (ECS 문서에서 "instance type diversification" 관련 권장 사항을 찾아 보세요.)

## 1.5 EC2 Launch Template의 보안 설정

`infra/foundation/ec2-capacity.tf`의 `user_data`와 `metadata_options`를 열어서 각 설정의 의미를 확인하세요.

| 설정 | 의미 |
| --- | --- |
| `http_tokens = required`, `hop_limit = 1` | IMDSv2를 강제합니다. bridge 모드 컨테이너는 hop이 하나 더 있어서 IMDS에 닿지 못합니다. |
| `ECS_AWSVPC_BLOCK_IMDS=true` | `awsvpc` 태스크에서 인스턴스 IMDS로 가는 접근을 차단합니다. **태스크가 인스턴스 Role을 훔쳐 쓸 수 없게** 하는 설정입니다 (Module 7에서 검증). |
| `ECS_ENABLE_SPOT_INSTANCE_DRAINING=true` | Spot 회수 2분 전 알림을 받으면 인스턴스를 DRAINING으로 바꿉니다. |
| `ECS_CONTAINER_STOP_TIMEOUT=120s` | 태스크 정의에 `stopTimeout`이 없을 때 쓰는 기본값입니다. 원래 기본값은 30초입니다. |
| `ECS_IMAGE_PULL_BEHAVIOR=prefer-cached` | 캐시된 이미지가 있으면 pull하지 않습니다. 태스크 시작이 빨라지는 대신 **mutable 태그를 쓰면 위험**합니다. |

## ✅ 체크포인트

- [ ] `terraform output`에 ECR URL 4개와 ALB DNS가 보인다.
- [ ] `aws ecs describe-clusters` 결과에서 capacity provider 3개(FARGATE, FARGATE_SPOT, ecs-ws-ec2)가 보인다.
- [ ] `curl $ALB`가 `no route` (404)를 반환한다.

---
➡️ 다음: [Module 2. 빌드 · 배포 · Service Connect](02-build-deploy-service-connect.md)
