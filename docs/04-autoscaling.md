# Module 4. Auto Scaling 심화

## 목표

- 동기 API(api)와 비동기 consumer(worker)에 맞는 **서로 다른 스케일링 메트릭**을 설계합니다.
- SQS 큐 길이가 아니라 **태스크당 backlog**를 metric math로 계산해 target tracking에 씁니다.
- **Task Scale-in Protection**으로 처리 중인 작업이 scale-in 때문에 끊기지 않게 합니다.

## 4.1 활성화

`infra/services/terraform.tfvars`

```hcl
enable_autoscaling     = true
worker_process_seconds = 1
worker_backlog_target  = 10
```

```bash
terraform apply
aws application-autoscaling describe-scaling-policies --service-namespace ecs \
  --query 'ScalingPolicies[].{name:PolicyName,alarms:Alarms[].AlarmName}'
```

Target tracking 정책은 CloudWatch 알람 2개(**AlarmHigh**: scale-out, **AlarmLow**: scale-in)를 자동으로 만듭니다.
두 알람의 `EvaluationPeriods`와 `DatapointsToAlarm`을 비교해 보세요. scale-in 알람이 scale-out보다 훨씬 보수적입니다 (기본 15분).

## 4.2 api: CPU target tracking

```bash
python3 scripts/loadgen.py --url "$ALB/burn?ms=150" --concurrency 40 --duration 600
```

```bash
scripts/watch-service.sh api
```

❓ **생각해보기**
1. `ECSServiceAverageCPUUtilization`은 **서비스 전체 태스크의 평균**입니다. 태스크 하나만 100%이고 나머지는 10%라면 어떻게 될까요?
2. 이 앱은 CPU 바운드(`/burn`)라서 CPU가 좋은 신호입니다. I/O 바운드 API(대부분 DB 대기)라면 CPU보다 나은 메트릭은 무엇일까요?
   (`ALBRequestCountPerTarget`. 단, Blue/Green에서는 target group이 바뀌면 `ResourceLabel`도 바뀐다는 점을 고려하세요.)
3. Python GIL 때문에 이 컨테이너는 vCPU 0.5를 넘게 쓰지 못합니다. 태스크 CPU를 1024로 늘리면 처리량이 늘어날까요? (uvicorn `--workers` 와 연결)

## 4.3 worker: Backlog per Task

### 왜 큐 길이(`ApproximateNumberOfMessagesVisible`)만으로는 안 되는가

큐에 메시지가 1,000개 있을 때 태스크가 1개인 상황과 50개인 상황은 전혀 다릅니다. 큐 길이에 target tracking을 걸면,
태스크를 늘려도 메트릭이 **즉시 줄지 않아서** 계속 과도하게 scale-out합니다. 태스크 수로 나눈 값이 필요합니다.

```
backlog_per_task = visible / running_tasks
target           = 허용 가능한 지연(초) / 메시지당 처리 시간(초)
                 = 10초 / 1초 = 10
```

`infra/services/autoscaling.tf`의 `customized_metric_specification.metrics`를 읽어 보세요.
SQS 메트릭과 **Container Insights의 `RunningTaskCount`**를 metric math로 조합합니다. 0으로 나누지 않도록 `IF(tasks > 0, tasks, 1)`도 넣었습니다.

### 🧪 실험

```bash
# 터미널 1
scripts/watch-service.sh worker

# 터미널 2: 메시지 2,000개 투입
curl -s -XPOST "$ALB/orders/bulk?count=2000"

# 터미널 3: 큐 상태
watch -n 10 "aws sqs get-queue-attributes --queue-url $QUEUE_URL \
  --attribute-names ApproximateNumberOfMessages ApproximateNumberOfMessagesNotVisible --output text"
```

관찰할 것:
- 첫 scale-out까지 걸린 시간. SQS 메트릭은 **1분 해상도**이고 몇 분 지연될 수 있습니다.
- 최대 태스크 수(`max_capacity=20`)에 걸리는지
- 큐가 빈 뒤 scale-in이 시작되기까지의 시간

❓ 메시지 2,000개, 처리 1초, 최대 20 태스크라면 이론상 전부 처리하는 데 몇 분이 걸릴까요? 실제 결과와 비교하고 차이의 원인을 찾아 보세요.

## 4.4 🔍 Deep Dive: Task Scale-in Protection

scale-in이 일어나면 ECS는 **어떤 태스크를 죽일지 직접 고릅니다.** 메시지 10개 중 7개를 처리하던 태스크가 선택될 수도 있습니다.
`app/worker/worker.py`의 `set_protection()`은 배치 처리를 시작할 때 ECS Agent의 **Task Protection 엔드포인트**를 호출합니다.

```
PUT $ECS_AGENT_URI/task-protection/v1/state
{"ProtectionEnabled": true, "ExpiresInMinutes": 10}
```

이 엔드포인트는 ECS agent가 **task role 자격 증명으로** `UpdateTaskProtection` API를 대신 호출하는 방식입니다. 그래서 worker task role에 `ecs:UpdateTaskProtection` 권한이 있어야 합니다 (`iam.tf`의 `worker_task` 정책). 권한이 없으면 엔드포인트가 `HTTP 400`과 `AccessDeniedException` 본문을 돌려주고, worker 로그에 `task protection update failed`가 찍힙니다.

```bash
# 보호 상태 조회
aws ecs get-task-protection --cluster $CLUSTER \
  --tasks $(aws ecs list-tasks --cluster $CLUSTER --service-name worker --query 'taskArns' --output text) \
  --query 'protectedTasks[].[taskArn,protectionEnabled,expirationDate]' --output text
```

🧪 **실험**: 메시지가 처리되는 동안 worker desired를 1로 강제로 줄이고, 어떤 태스크가 먼저 종료되는지 확인하세요.

```bash
aws ecs update-service --cluster $CLUSTER --service worker --desired-count 1 >/dev/null
aws ecs describe-services --cluster $CLUSTER --services worker --query 'services[0].events[:5].message'
```

보호된 태스크가 남아 있으면 서비스 이벤트에 **"unable to scale in due to task protection"** 같은 메시지가 남습니다.

| 종료 원인 | Task Protection으로 막을 수 있나? | 필요한 대응 |
| --- | --- | --- |
| Auto Scaling scale-in | ✅ | protection |
| 롤링 배포 (구 태스크 종료) | ✅ (보호가 풀리거나 만료될 때까지 대기) | protection + `ExpiresInMinutes` 적절히 설정 |
| Fargate Spot 회수 | ❌ | SIGTERM 처리 (graceful shutdown) |
| 태스크 크래시 / OOM | ❌ | SQS visibility timeout + DLQ, 멱등성 |
| `aws ecs stop-task` | ❌ | - |

❓ **생각해보기**: protection을 켰다 껐다 하는 API 호출이 메시지마다 일어나면 어떤 문제가 생길까요? (Agent API rate limit, 지연)
이 앱이 **배치 단위**로 켜고, 큐가 두 번 연속 비었을 때만 끄는 이유를 설명해 보세요.

## 4.5 (선택) 예측 스케일링 & Step Scaling

- 트래픽 패턴이 주기적이라면 ECS 서비스용 **Predictive Scaling** 정책을 검토해 보세요. 메트릭 이력을 바탕으로 미리 스케일아웃합니다.
- 급격한 burst에는 target tracking보다 **Step Scaling**(임계치 구간별로 증가량을 따로 지정)이 더 빠를 수 있습니다. 두 정책을 함께 쓰면 어떻게 동작하는지 문서에서 확인하세요.

## ✅ 체크포인트

- [ ] backlog-per-task 메트릭을 CloudWatch 콘솔의 metric math로 직접 그려 봤다.
- [ ] worker가 처리 중일 때 `protectionEnabled=true`인 것을 확인했다.
- [ ] Task Protection으로 막을 수 없는 종료 원인 3가지를 설명할 수 있다.

---
➡️ 다음: [Module 5. Observability & Debugging](05-observability.md)
