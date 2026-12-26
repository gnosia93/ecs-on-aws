# Module 3. Capacity & Placement (Level 300–400)

## 목표

- Capacity Provider Strategy의 `base`와 `weight` 분배를 직접 계산하고 결과와 비교합니다.
- EC2 Capacity Provider에서 **0대 → N대** scale-out을 관찰하고, CAS 지연의 구성 요소를 이해합니다.
- `awsvpc` 모드의 **ENI 밀도 문제**와 **ENI Trunking**을 실험으로 확인합니다.
- `binpack`과 `spread` 전략의 비용과 가용성 트레이드오프를 비교합니다.

## 3.1 Fargate + Fargate Spot 혼합

`infra/services/terraform.tfvars`

```hcl
api_capacity      = "fargate_spot_mix"
api_desired_count = 6
```

```bash
terraform apply
```

전략은 `FARGATE base=2 weight=1` + `FARGATE_SPOT base=0 weight=3`입니다.

❓ **먼저 계산하세요**: desired=6이면 FARGATE와 FARGATE_SPOT에 각각 몇 개가 배치될까요?

<details><summary>정답</summary>

1. base를 먼저 채웁니다 → FARGATE 2
2. 나머지 4개를 weight 1:3으로 나눕니다 → FARGATE 1, FARGATE_SPOT 3
3. 합계 FARGATE 3 / FARGATE_SPOT 3

</details>

```bash
aws ecs list-tasks --cluster $CLUSTER --service-name api --query taskArns --output text \
  | xargs aws ecs describe-tasks --cluster $CLUSTER --tasks \
  --query 'tasks[].capacityProviderName' --output text | tr '\t' '\n' | sort | uniq -c
```

> ⚠️ `api_desired_count`는 `ignore_changes`라서 Terraform이 반영하지 않습니다. 이미 서비스가 있으면 CLI로 바꾸세요.
> `aws ecs update-service --cluster $CLUSTER --service api --desired-count 6`

❓ **생각해보기**
- Fargate Spot이 회수되면 태스크는 **SIGTERM → 2분 → 종료**됩니다. ALB 뒤의 API 서버에서 이 2분은 충분할까요? 무엇이 필요할까요? (`deregistration_delay`, graceful shutdown, `minimumHealthyPercent`)
- Spot 용량이 아예 없으면 ECS는 FARGATE로 **자동 fallback하지 않습니다.** 태스크는 PROVISIONING에 머뭅니다. `base`를 두는 이유가 여기에 있습니다.

## 3.2 EC2 Capacity Provider: 0대에서 시작하기

```hcl
api_capacity      = "ec2"
api_placement     = "spread_az"
```

```bash
terraform apply
aws ecs update-service --cluster $CLUSTER --service api --desired-count 4 >/dev/null
```

세 개의 터미널에서 동시에 관찰하세요.

```bash
# 1) 서비스와 태스크 (PROVISIONING 상태 확인)
scripts/watch-service.sh api

# 2) ASG desired / instances
watch -n 10 "aws autoscaling describe-auto-scaling-groups --auto-scaling-group-names $ASG \
  --query 'AutoScalingGroups[0].[DesiredCapacity,length(Instances)]' --output text"

# 3) 컨테이너 인스턴스 등록 상태와 남은 리소스
watch -n 10 "aws ecs list-container-instances --cluster $CLUSTER --query containerInstanceArns --output text \
  | xargs -r aws ecs describe-container-instances --cluster $CLUSTER --container-instances \
  --query 'containerInstances[].[ec2InstanceId,status,runningTasksCount,remainingResources[?name==\`CPU\`].integerValue|[0],remainingResources[?name==\`MEMORY\`].integerValue|[0]]' --output text"
```

🔍 **CAS 지연 구성 요소** (각 구간을 측정해 보세요)

```
태스크 PROVISIONING
  → CapacityProviderReservation 메트릭 발행 (1분 주기)
  → ASG target tracking 알람 → desired 증가
  → EC2 부팅 + ECS Agent 등록 (instance_warmup_period)
  → 태스크 배치 → ENI attach → 이미지 pull
```

❓ 4개 태스크(각 0.5 vCPU / 1 GiB)를 배치하는 데 `m6i.large`(2 vCPU / 8 GiB)가 몇 대 필요할까요? CPU 기준으로는 1대면 충분해 보이지만 실제로 뜬 대수를 확인하세요.

## 3.3 🔍 Deep Dive: awsvpc ENI 밀도와 ENI Trunking

`awsvpc` 모드에서는 태스크마다 **ENI 하나**를 씁니다. `m6i.large`의 최대 ENI는 3개이고 그중 하나는 인스턴스 primary ENI입니다.
그래서 **trunking 없이는 인스턴스당 태스크 2개**가 한계입니다. CPU와 메모리가 남아도 더 들어가지 못합니다.

```bash
# 인스턴스 ENI 한도 확인
aws ec2 describe-instance-types --instance-types m6i.large \
  --query 'InstanceTypes[0].NetworkInfo.MaximumNetworkInterfaces'
```

### Trunking 활성화

```bash
# 계정 기본값으로 활성화 (이후 등록되는 컨테이너 인스턴스부터 적용)
aws ecs put-account-setting-default --name awsvpcTrunking --value enabled

# 이미 떠 있는 인스턴스는 적용되지 않는다 -> 교체
aws autoscaling start-instance-refresh --auto-scaling-group-name $ASG \
  --preferences '{"MinHealthyPercentage":50,"InstanceWarmup":120}'
```

`managed_draining`이 켜져 있으므로 인스턴스 리프레시 중에 태스크는 DRAINING을 거쳐 새 인스턴스로 옮겨집니다.

```bash
# trunk ENI 가 붙었는지 확인 (attachment type: eni + trunk)
aws ecs describe-container-instances --cluster $CLUSTER \
  --container-instances $(aws ecs list-container-instances --cluster $CLUSTER --query 'containerInstanceArns' --output text) \
  --query 'containerInstances[].{id:ec2InstanceId,attachments:attachments[].type,trunk:attributes[?name==`ecs.awsvpc-trunk-id`].value|[0]}'
```

🧪 **실험**: desired를 10으로 늘리고, trunking 전과 후에 필요한 인스턴스 대수를 비교하세요.

❓ **생각해보기**
- Trunking을 쓰면 인스턴스 primary ENI 외에 trunk ENI 하나가 더 붙습니다. 태스크 ENI는 branch ENI(VLAN)로 만들어집니다. Security Group은 태스크 단위로 계속 적용될까요?
- trunking을 지원하는 인스턴스 타입과 타입별 최대 태스크 수는 ECS 문서의 "ENI trunking" 표에서 확인하세요.

## 3.4 Placement Strategy: spread vs binpack

```hcl
api_placement = "binpack"   # binpack(memory)
```

```bash
terraform apply
aws ecs update-service --cluster $CLUSTER --service api --desired-count 6 >/dev/null
```

인스턴스별 `runningTasksCount`와 AZ 분포를 `spread_az`일 때와 비교하세요.

| 전략 | 장점 | 단점 | 적합한 워크로드 |
| --- | --- | --- | --- |
| `spread(attribute:ecs.availability-zone)` → `spread(instanceId)` | AZ와 인스턴스 장애 내성 | 인스턴스 활용률 낮음 → CAS가 더 많은 인스턴스 유지 | 상시 운영 API |
| `binpack(memory)` | 인스턴스 수 최소화 → 비용 절감, CAS scale-in이 잘 됨 | 한 인스턴스 장애의 영향 범위가 큼 | 배치, 개발 환경 |

❓ **400-level 질문**: `binpack`과 CAS(`target_capacity=100`), `managed_termination_protection`을 함께 쓰면, 태스크가 줄어든 뒤 인스턴스는 **언제** 줄어들까요?
spread일 때는 태스크가 인스턴스마다 흩어져 있어서 "빈 인스턴스"가 잘 생기지 않습니다. 이 상황이 비용에 어떤 영향을 줄지 생각해 보세요.

## 3.5 원복

다음 Lab의 비용을 줄이려면 api를 Fargate로 되돌리세요. ASG는 태스크가 빠진 뒤 CAS에 의해 자동으로 0대가 됩니다 (약 15분 소요).

```hcl
api_capacity = "fargate"
```

```bash
terraform apply
aws ecs update-service --cluster $CLUSTER --service api --desired-count 2 >/dev/null
```

> 참고: 2025년에 출시된 **Amazon ECS Managed Instances**는 EC2 인스턴스 선택, 패치, 스케일링을 AWS가 관리하는 세 번째 용량 유형입니다.
> 이 Lab에서 직접 다룬 ASG, AMI, ENI 밀도 문제를 얼마나 덜어 주는지, 그리고 비용 구조는 어떻게 다른지 비교해 보세요.

## ✅ 체크포인트

- [ ] base/weight 분배를 계산했고 실제 결과와 일치했다.
- [ ] EC2 0대에서 첫 태스크가 RUNNING이 되기까지 걸린 시간을 구간별로 설명할 수 있다.
- [ ] trunking 전후 인스턴스당 태스크 수 차이를 확인했다.

---
➡️ 다음: [Module 4. Auto Scaling 심화](04-autoscaling.md)
