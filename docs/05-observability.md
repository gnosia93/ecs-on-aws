# Module 5. Observability & Debugging

## 목표

- Container Insights(enhanced observability)로 **컨테이너 단위**까지 드릴다운합니다.
- 구조화 로그(JSON)를 CloudWatch Logs Insights로 분석합니다.
- FireLens(Fluent Bit) **커스텀 설정**으로 로그를 필터링하고 메타데이터를 붙입니다.
- ECS Exec와 Task Metadata Endpoint로 실행 중인 태스크 내부를 조사합니다.

## 5.1 Container Insights (enhanced)

CloudWatch 콘솔 → **Container Insights** → 클러스터 `ecs-ws` → 서비스 → 태스크 → 컨테이너 순으로 드릴다운합니다.

부하를 걸어 두고 보면 차이가 잘 보입니다.

```bash
python3 scripts/loadgen.py --url "$ALB/products" --concurrency 20 --duration 600 &
```

🧪 **실험**: api 태스크 안에서 **Envoy(`ecs-service-connect-*`) 컨테이너**와 **앱 컨테이너**의 CPU와 메모리를 따로 확인하세요.
Service Connect 사이드카의 오버헤드는 태스크 리소스의 몇 %쯤 될까요? 태스크 사이징 때 이 값을 고려해야 합니다.

```bash
# 메트릭 이름 탐색 (enhanced 에서 추가된 컨테이너 레벨 메트릭)
aws cloudwatch list-metrics --namespace ECS/ContainerInsights \
  --dimensions Name=ClusterName,Value=$CLUSTER Name=ServiceName,Value=api \
  --query 'Metrics[].MetricName' --output text | tr '\t' '\n' | sort -u
```

## 5.2 Logs Insights로 구조화 로그 분석

api는 요청마다 JSON 한 줄을 남깁니다 (`app/api/main.py`의 `access_log` 미들웨어).

로그 그룹 `/ecs/ecs-ws/api`를 선택하고 다음 쿼리를 실행하세요.

```sql
-- 경로별 p50 / p99 지연과 에러 수
fields @timestamp, path, status, latency_ms
| filter msg = "request" and path != "/health"
| stats count(*) as req,
        pct(latency_ms, 50) as p50,
        pct(latency_ms, 99) as p99,
        sum(status >= 500) as errors
  by path
| sort req desc
```

```sql
-- 버전별 에러율 (Module 6 배포 실습 때 다시 사용)
filter msg = "request"
| stats sum(status >= 500) * 100 / count(*) as error_pct, count(*) as req by version, bin(1m)
```

❓ 응답 지연이 튄 시간대의 요청을 ALB access log나 X-Ray 트레이스와 연결하려면 무엇이 필요할까요? 로그의 `trace_id` 필드(`X-Amzn-Trace-Id` 헤더)를 확인하세요.

## 5.3 FireLens: 커스텀 Fluent Bit 설정

### 현재 상태의 문제

```sql
filter path = "/health" | stats count(*) by bin(5m)
```

ALB 헬스체크(10초마다 × AZ 수 × 태스크 수)와 컨테이너 헬스체크(10초마다) 로그가 전체 로그의 상당 부분을 차지합니다.
CloudWatch Logs는 **수집량(GB) 기준으로 과금**됩니다.

### FireLens로 전환

`app/log-router/extra.conf`를 읽어 보세요. 세 가지 필터가 있습니다.
1. `grep Exclude`: `/health`가 포함된 레코드를 버립니다.
2. `parser json`: `log` 문자열 안의 앱 JSON을 최상위 필드로 펼칩니다. 이 필터가 없으면 레코드가 `{"log":"{\"msg\":...}"}` 형태로 중첩되어 5.2의 Logs Insights 쿼리(`msg = "request"`)가 아무것도 찾지 못합니다.
3. `modify Add`: 모든 레코드에 `workshop` 필드를 추가합니다.

```hcl
# terraform.tfvars
enable_firelens = true
```

```bash
terraform apply
```

🔍 **변경 내용 확인**

```bash
aws ecs describe-task-definition --task-definition ecs-ws-api \
  --query 'taskDefinition.containerDefinitions[].{name:name,log:logConfiguration.logDriver,dependsOn:dependsOn,firelens:firelensConfiguration}'
```

- `log-router` 컨테이너가 추가되었고, 앱 컨테이너의 `logDriver`가 `awsfirelens`로 바뀌었습니다.
- 앱 컨테이너는 log-router가 **START** 상태가 된 뒤에 시작됩니다 (`dependsOn`).
- `config-file-type = file`: 설정 파일이 **이미지 안에** 있습니다. Fargate는 S3에서 설정을 받는 `s3` 타입을 지원하지 않아서 커스텀 이미지를 썼습니다.
- ⚠️ **권한 주체가 바뀝니다.** awslogs 드라이버는 *execution role*로 로그를 쓰지만, FireLens에서는 태스크 안의 Fluent Bit이 로그를 보내므로 *task role*에 `logs:CreateLogStream`/`logs:PutLogEvents`가 필요합니다 (`iam.tf`의 `firelens` 정책). 이 권한이 없으면 log-router 로그(`/ecs/ecs-ws/firelens`)에 `CreateLogStream ... AccessDeniedException`이 찍히고 앱 로그는 **조용히 유실**됩니다. 태스크는 계속 정상으로 보입니다.

배포 후 로그 그룹 `/ecs/ecs-ws/api`의 `firelens/` 스트림을 확인하세요.
- `/health` 로그가 사라졌나요?
- `ecs_task_arn`, `ecs_cluster`, `container_name` 같은 메타데이터 필드가 붙었나요? (`enable-ecs-log-metadata`)

❓ **심화 질문**
1. log-router 컨테이너가 OOM으로 죽으면 앱은 어떻게 될까요? (`essential = true`) 반대로 `essential = false`이면 어떤 위험이 있을까요?
2. awslogs 드라이버의 `mode = non-blocking` + `max-buffer-size`는 어떤 장애를 막고, 대신 무엇을 포기하나요? FireLens 환경에서는 이 역할을 무엇이 대신하나요?
3. 에러 로그(`level=ERROR`)만 별도 로그 그룹이나 S3로 보내려면 `extra.conf`를 어떻게 바꿔야 할까요? (`rewrite_tag` 필터)

## 5.4 ECS Exec

```bash
TASK=$(aws ecs list-tasks --cluster $CLUSTER --service-name api --query 'taskArns[0]' --output text)

# 태스크가 Exec 가능한 상태인지 (managedAgents 확인)
aws ecs describe-tasks --cluster $CLUSTER --tasks $TASK \
  --query 'tasks[0].{exec:enableExecuteCommand,agents:containers[?name==`api`].managedAgents[]}'

aws ecs execute-command --cluster $CLUSTER --task $TASK --container api --interactive --command "/bin/sh"
```

> Exec가 실패하면 [amazon-ecs-exec-checker](https://github.com/aws-containers/amazon-ecs-exec-checker)로 사전 조건(IAM, SSM Endpoint, 플러그인)을 점검하세요.

### Task Metadata Endpoint v4 탐색 (컨테이너 안에서)

```sh
echo $ECS_CONTAINER_METADATA_URI_V4
curl -s $ECS_CONTAINER_METADATA_URI_V4        | python -m json.tool | head -40   # 컨테이너 메타데이터
curl -s $ECS_CONTAINER_METADATA_URI_V4/task   | python -m json.tool | head -60   # 태스크 전체 (다른 컨테이너 포함)
curl -s $ECS_CONTAINER_METADATA_URI_V4/task/stats | python -c "import sys,json; d=json.load(sys.stdin); print(list(d.keys()))"
echo $ECS_AGENT_URI    # Task Protection API 가 이 주소에 있다
```

### 감사 로그

Exec 세션에서 입력한 명령과 출력은 `/ecs/ecs-ws/exec-audit` 로그 그룹에 남습니다 (클러스터의 `executeCommandConfiguration`).
CloudTrail에서는 `ExecuteCommand` API 이벤트로 **누가 어떤 태스크에 들어갔는지** 확인할 수 있습니다.

```bash
aws logs tail /ecs/ecs-ws/exec-audit --since 30m
```

❓ 운영 환경에서 Exec를 허용할 때 IAM으로 제한할 수 있는 조건 키는 무엇일까요? (`ecs:container-name`, `aws:ResourceTag/...`, `ecs:cluster`. Module 7 참고)

## 5.5 Service Connect 로그

`/ecs/ecs-ws/service-connect` 로그 그룹에서 Envoy 로그를 확인하세요. Module 8의 네트워크 장애 시나리오에서 이 로그가 결정적인 단서가 됩니다.

## ✅ 체크포인트

- [ ] Container Insights에서 Envoy 사이드카의 리소스 사용량을 확인했다.
- [ ] FireLens 적용 후 `/health` 로그가 수집되지 않는 것을 확인했다.
- [ ] ECS Exec로 Task Metadata Endpoint를 조회했고, Exec 감사 로그를 확인했다.

---
➡️ 다음: [Module 6. 배포 전략](06-deployments.md)
