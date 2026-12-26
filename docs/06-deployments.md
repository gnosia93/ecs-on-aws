# Module 6. 배포 전략

## 목표

- **Deployment Circuit Breaker**와 **CloudWatch Alarm 기반 롤백**이 각각 어떤 실패를 잡는지 구분합니다.
- **ECS Native Blue/Green**의 lifecycle 단계와 test listener, bake time을 이해합니다.
- **Lifecycle Hook (Lambda)**으로 프로덕션 트래픽 전환 전에 신규 버전을 자동 검증합니다.

## 6.0 준비: 버전별 이미지

코드는 같고 태그만 다른 이미지를 만듭니다. 앱은 `APP_VERSION` 환경변수(= 태그)로 자신의 버전을 응답에 넣습니다.

```bash
scripts/build-push.sh v2 api
scripts/build-push.sh v3 api
```

배포 내내 트래픽을 흘려 두세요.

```bash
python3 scripts/loadgen.py --url "$ALB/products" --concurrency 5 --duration 3600
```

---

## Part A. Rolling 배포의 두 가지 안전장치

### A-1. Circuit Breaker가 잡는 실패

Circuit breaker는 **태스크가 RUNNING / healthy 상태에 도달하지 못하는 경우**를 셉니다 (이미지 pull 실패, 즉시 크래시, 헬스체크 실패).
실패한 태스크 수가 임계값(desired 기반으로 계산되며 최소 3, 최대 200)에 도달하면 배포가 `FAILED`가 되고, `rollback = true`이면 마지막 `COMPLETED` 배포로 돌아갑니다.

Module 8의 시나리오 1에서 직접 경험합니다.

> 참고: 문서는 circuit breaker를 ECS deployment controller의 **rolling update 메커니즘**으로 설명합니다. Native Blue/Green에서는 주로 **lifecycle hook과 alarm**이 롤백 트리거 역할을 합니다 (Part B).
> 또 롤백할 `COMPLETED` 배포가 없으면 circuit breaker는 새 태스크를 띄우지 않고 배포가 **멈춘(stalled)** 상태로 남습니다.

### A-2. Circuit Breaker가 **못** 잡는 실패

```hcl
# terraform.tfvars
api_image_tag         = "v2"
api_fail_rate         = 0.3     # /products 의 30%가 500
enable_alarm_rollback = false   # 먼저 알람 없이
```

```bash
terraform apply
scripts/watch-service.sh api
```

배포는 **성공(COMPLETED)**합니다. 헬스체크(`/health`)는 정상이니까요. 사용자 트래픽의 30%는 실패하고 있는데도 말이죠.

```bash
for i in $(seq 1 20); do curl -s -o /dev/null -w "%{http_code} " "$ALB/products"; done; echo
```

### A-3. Alarm 기반 롤백

`infra/services/alb.tf`의 `api_5xx` 알람은 **최근 3분 중 1분이라도 5xx 비율 > 5%**이면 ALARM 상태가 됩니다.

> 🔍 왜 "3개 중 1개"일까요? ECS는 배포가 안정된 뒤 알람을 얼마나 더 지켜볼지를 **알람의 평가 기간으로 계산**합니다. ALB 메트릭은 1~2분 늦게 들어오기 때문에, "2분 연속(2/2)"으로 두면 알람이 모니터링이 끝난 **직후**에 울려 롤백을 놓칠 수 있습니다. 이 워크샵을 실제로 테스트할 때 이 현상이 재현되었습니다. 모니터링은 끝났는데 12초 늦게 ALARM이 됐습니다. 평가 기간은 길게, 감지 조건은 느슨하게 잡아야 합니다. `describe-service-deployments`의 `alarms.status`와 `triggeredAlarmNames`로 ECS가 알람을 감지했는지 확인할 수 있습니다.

먼저 정상 버전으로 되돌린 뒤, 알람을 켠 상태에서 다시 배포합니다.

```hcl
api_image_tag         = "v1"
api_fail_rate         = 0
enable_alarm_rollback = true
```

```bash
terraform apply && aws ecs wait services-stable --cluster $CLUSTER --services api
```

```hcl
api_image_tag = "v2"
api_fail_rate = 0.3
```

```bash
terraform apply
scripts/watch-service.sh api
```

관찰할 것:
- 서비스 이벤트에 알람 때문에 롤백했다는 메시지가 남는가?
- `aws ecs describe-services ... --query 'services[0].deployments'`의 `rolloutState`와 `rolloutStateReason`
- **배포가 COMPLETED 된 뒤에도** 알람이 울리면 롤백되나요? (ECS 문서에서 *bake time*과 alarm 모니터링 기간을 찾아 보세요.)

❓ **생각해보기**: 이 알람은 ALB **전체** 5xx를 봅니다. 구 버전과 신 버전이 섞여 있는 롤링 배포 중에는 신 버전만의 에러율이 희석됩니다.
배포 초기(신 버전 태스크가 1/N일 때)에 감지하려면 알람을 어떻게 설계해야 할까요?

> 다음 Part 전에 `api_image_tag = "v1"`, `api_fail_rate = 0`으로 되돌리고 apply하세요. Terraform state의 이미지 태그와 롤백된 서비스 상태가 서로 다를 수 있다는 점도 확인해 두세요. 이것이 **IaC + 자동 롤백의 drift 문제**입니다.

---

## Part B. ECS Native Blue/Green

### B-1. 구조

```
              prod listener :80                     test listener :8080
              rule: blue 100 / green 0              rule: blue 100 / green 0
                        │                                   │
   ┌────────────────────┼──────────── 배포 중 ──────────────┼─────────────────┐
   │ RECONCILE_SERVICE  │                                   │                 │
   │ PRE_SCALE_UP       │                                   │                 │
   │ SCALE_UP           │  green TG 에 신규 리비전 태스크를 100% 띄움            │
   │ POST_SCALE_UP      │                                   │                 │
   │ TEST_TRAFFIC_SHIFT │                                   └─▶ green 100     │
   │ POST_TEST_TRAFFIC_SHIFT  ◀── 🪝 Lambda hook: :8080 으로 green 검증         │
   │ PRODUCTION_TRAFFIC_SHIFT ─▶ green 100                                    │
   │ POST_PRODUCTION_TRAFFIC_SHIFT                                            │
   │ BAKE_TIME (blue 태스크 유지 → 즉시 롤백 가능)                               │
   │ CLEAN_UP (blue 태스크 종료)                                               │
   └──────────────────────────────────────────────────────────────────────────┘
```

`infra/services/services.tf`에서 다음 부분을 찾아 보세요.
- `load_balancer.advanced_configuration`: alternate TG, prod/test listener rule, **ECS infrastructure role**
- `deployment_configuration.lifecycle_hook`: `POST_TEST_TRAFFIC_SHIFT` 단계에서 Lambda 호출
- `aws_lb_listener_rule.*.lifecycle.ignore_changes = [action]`: ECS가 가중치를 바꾸므로 Terraform이 되돌리면 안 됩니다

### B-2. Blue/Green으로 전환

```hcl
api_deployment_strategy = "BLUE_GREEN"
bake_time_minutes       = 3
api_image_tag           = "v1"
api_fail_rate           = 0
```

```bash
terraform apply
aws ecs wait services-stable --cluster $CLUSTER --services api
```

### B-3. 정상 버전(v2) 배포 관찰

```hcl
api_image_tag = "v2"
```

```bash
terraform apply
```

터미널 두 개로 prod와 test 리스너를 동시에 관찰하세요.

```bash
# prod
while true; do echo "prod: $(curl -s $ALB/version)"; sleep 2; done
# test
while true; do echo "test: $(curl -s $ALB_TEST/version)"; sleep 2; done
```

배포의 lifecycle 단계를 조회합니다.

```bash
SVC_ARN=$(aws ecs describe-services --cluster $CLUSTER --services api --query 'services[0].serviceArn' --output text)
# apply 직후에는 새 배포가 목록에 아직 없을 수 있다 → 진행 중인 배포만 골라서 조회
DEP=$(aws ecs list-service-deployments --cluster $CLUSTER --service api --status PENDING IN_PROGRESS \
  --query 'serviceDeployments[0].serviceDeploymentArn' --output text)
echo $DEP   # None 이면 몇 초 뒤 다시 실행
watch -n 5 "aws ecs describe-service-deployments --service-deployment-arns $DEP \
  --query 'serviceDeployments[0].{status:status,stage:lifecycleStage,source:sourceServiceRevisions[].arn,target:targetServiceRevision.arn}'"
```

```bash
# listener rule 가중치가 실제로 바뀌는지
aws elbv2 describe-rules --listener-arn $(terraform -chdir=$WS_ROOT/infra/foundation output -raw prod_listener_arn) \
  --query 'Rules[?Priority==`10`].Actions[0].ForwardConfig.TargetGroups'

# hook Lambda 로그
aws logs tail /aws/lambda/ecs-ws-bg-hook --since 10m --follow
```

관찰할 것:
1. test 리스너가 먼저 `v2`로 바뀌고, 그동안 prod는 `v1`을 유지하는 구간이 있나요?
2. prod 전환은 점진적인가요, 한 번에 일어나나요?
3. bake time 동안 blue 태스크는 몇 개 남아 있나요? (`aws ecs list-tasks --service-name api`) 이 동안 **비용이 2배**입니다.

### B-4. 불량 버전(v3) 배포 → Hook이 차단

```hcl
api_image_tag = "v3"
api_fail_rate = 0.5
```

```bash
terraform apply
aws logs tail /aws/lambda/ecs-ws-bg-hook --since 5m --follow
```

기대 결과:
- Lambda가 test 리스너에서 에러율 약 50%를 측정하고 `hookStatus: FAILED`를 반환합니다.
- ECS가 배포를 롤백합니다. **prod 리스너는 한 번도 v3를 응답하지 않습니다.**

```bash
aws ecs describe-service-deployments --service-deployment-arns \
  $(aws ecs list-service-deployments --cluster $CLUSTER --service api --query 'serviceDeployments[0].serviceDeploymentArn' --output text) \
  --query 'serviceDeployments[0].{status:status,reason:statusReason,rollback:rollback}'
```

### B-5. 🔍 Deep Dive & 토론

| | Rolling | Native Blue/Green | CodeDeploy Blue/Green (기존 방식) |
| --- | --- | --- | --- |
| 추가 리소스 | 없음 | TG 2개, listener rule, infrastructure role | CodeDeploy 앱/배포 그룹, TG 2개 |
| 배포 중 용량 | maxPercent까지 | **2배** (bake time 동안 계속) | 2배 |
| 프로덕션 전 검증 | ❌ | ✅ test listener + lifecycle hook | ✅ test listener + hook |
| 롤백 속도 | 구 태스크를 다시 띄움 (분 단위) | 리스너 가중치만 되돌림 (bake time 중 초 단위) | 리스너 전환 |
| Service Connect 함께 사용 | ✅ | ✅ | ❌ |
| deployment controller | ECS | **ECS** | CODE_DEPLOY |

❓ **생각해보기**
1. 이 Lambda hook은 test 리스너로 **외부 경로(ALB)**를 통해 검증합니다. Lambda가 VPC 안에 있는데도 ALB SG에 NAT EIP를 열어 둔 이유는? (`infra/foundation/alb.tf`) 더 나은 설계는 무엇일까요?
2. Hook이 `IN_PROGRESS`를 반환하면 ECS는 일정 간격으로 다시 호출합니다. 5분짜리 통합 테스트를 Lambda 타임아웃 없이 돌리려면 어떻게 설계해야 할까요? (Step Functions, CodeBuild, `callBackDelay`)
3. DB 스키마 변경이 포함된 배포라면 blue와 green이 **동시에** 같은 DB를 쓰는 구간이 있습니다. 어떤 마이그레이션 전략이 필요할까요? (expand/contract)
4. 최근 ECS에 추가된 **Linear / Canary** 배포 전략과 비교해 보세요. 이 워크샵의 Terraform 코드에서 무엇을 바꾸면 될까요?

## 6.6 원복

```hcl
api_deployment_strategy = "ROLLING"   # 또는 BLUE_GREEN 유지
api_image_tag           = "v1"
api_fail_rate           = 0
enable_alarm_rollback   = false
```

## ✅ 체크포인트

- [ ] Circuit breaker가 잡는 실패와 alarm이 잡는 실패의 예시를 각각 들 수 있다.
- [ ] Blue/Green 배포에서 test 리스너만 신규 버전을 응답하는 구간을 관찰했다.
- [ ] 불량 버전이 hook에 의해 프로덕션 노출 없이 롤백되는 것을 확인했다.

---
➡️ 다음: [Module 7. 보안 하드닝](07-security.md)
