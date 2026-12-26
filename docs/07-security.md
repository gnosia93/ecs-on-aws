# Module 7. 보안 하드닝

## 목표

- Execution Role과 Task Role의 경계를 이해하고, 컨테이너가 탈취됐을 때의 **영향 범위**를 직접 확인합니다.
- Trust policy 조건으로 **confused deputy** 공격을 막습니다.
- 시크릿 주입 방식의 한계와 대안을 비교합니다.
- Read-only root filesystem, capability drop, non-root를 적용하고 **운영 편의성(Exec)과의 트레이드오프**를 확인합니다.

## 7.1 Execution Role vs Task Role

| | Execution Role | Task Role |
| --- | --- | --- |
| 사용 주체 | ECS Agent / Fargate 플랫폼 | 컨테이너 안의 애플리케이션 |
| 사용 시점 | 태스크 **시작 전** (pull, 시크릿, 로그 설정) | 태스크 실행 중 계속 |
| 이 워크샵의 권한 | ECR pull, Logs, `secretsmanager:GetSecretValue` | SQS, ssmmessages(Exec) |
| 컨테이너 안에서 이 Role의 자격증명을 얻을 수 있나? | ❌ | ✅ |

### 🧪 컨테이너가 탈취됐다고 가정하기

```bash
TASK=$(aws ecs list-tasks --cluster $CLUSTER --service-name api --query 'taskArns[0]' --output text)
aws ecs execute-command --cluster $CLUSTER --task $TASK --container api --interactive --command "/bin/sh"
```

```sh
# 1) Task Role 자격증명 엔드포인트 (169.254.170.2)
curl -s 169.254.170.2$AWS_CONTAINER_CREDENTIALS_RELATIVE_URI \
  | python -c "import sys,json; d=json.load(sys.stdin); print(d['RoleArn'], d['Expiration'])"

# 2) 환경변수에 노출된 시크릿?  (inventory 태스크에서 실행해 보세요)
env | grep -i password
```

❓ **생각해보기**
1. 공격자가 api 컨테이너에서 RCE를 얻으면 무엇을 할 수 있을까요? `infra/services/iam.tf`의 `api_task` 정책을 보고 답하세요. SQS에 메시지를 **보내는** 것만 가능하다는 점이 worker에게 어떤 의미가 있을까요? (worker는 메시지를 신뢰해도 될까요?)
2. Task Role에 붙은 `ecs-exec` 정책(ssmmessages)이 공격자에게 쓸모가 있을까요?

## 7.2 Confused Deputy 방지

`infra/services/iam.tf`의 `ecs_tasks_assume` trust policy를 보세요.

```json
"Condition": {
  "StringEquals": { "aws:SourceAccount": "<account-id>" },
  "ArnLike":      { "aws:SourceArn": "arn:aws:ecs:<region>:<account-id>:*" }
}
```

이 조건이 없으면 **다른 AWS 계정**의 ECS 태스크 정의가 이 Role ARN을 `taskRoleArn`으로 지정했을 때 막을 수 있는 장치가 trust policy에 없습니다.

🧪 **실험**: `aws:SourceArn`을 특정 클러스터로 좁혀 보세요. `arn:aws:ecs:<region>:<account>:*`를 어떤 형태로 바꿔야 할까요?
태스크 Role을 assume할 때 SourceArn에는 무엇이 들어오는지(클러스터 ARN? 태스크 ARN?) 문서에서 확인하세요.

## 7.3 시크릿 주입 방식 비교

| 방식 | 장점 | 단점 |
| --- | --- | --- |
| 태스크 정의 `secrets` → 환경변수 (현재) | 앱 코드 변경 없음, 시작 시 1회 조회 | 컨테이너 내부 `env`, `/proc/1/environ`, EC2라면 `docker inspect`로 노출 / **로테이션하려면 태스크 재시작 필요** |
| 앱에서 SDK로 런타임 조회 + 캐싱 | 로테이션 반영, 노출 범위 축소 | 앱 코드 변경, Task Role에 권한 필요 |
| Secrets Manager Agent 등 사이드카 / 파일 마운트 | 앱은 로컬 HTTP나 파일만 읽음 | 사이드카 운영 부담 |

❓ Secrets Manager에서 시크릿을 로테이션하면, 실행 중인 inventory 태스크의 `DB_PASSWORD`는 바뀔까요? 어떻게 해야 반영될까요?

## 7.4 컨테이너 하드닝

```hcl
# terraform.tfvars
enable_hardening = true
```

```bash
terraform apply
aws ecs describe-task-definition --task-definition ecs-ws-api \
  --query 'taskDefinition.containerDefinitions[?name==`api`].{ro:readonlyRootFilesystem,user:user,linux:linuxParameters,mounts:mountPoints}'
```

적용 내용 (`infra/services/task-definitions.tf`의 `local.hardening`)
- `readonlyRootFilesystem = true`: 컨테이너 파일시스템에 쓰기 불가. 공격자가 바이너리를 내려받거나 바꾸기 어려워집니다.
- `/tmp`만 태스크 볼륨(ephemeral)으로 마운트해서 쓰기를 허용합니다.
  - ⚠️ Fargate bind mount 볼륨은 기본으로 **root:root 0755**로 만들어지므로, non-root 사용자는 쓸 수 없습니다. 이미지 Dockerfile의 `RUN chmod 1777 /tmp` + `VOLUME ["/tmp"]`가 이미지 경로의 권한을 볼륨에 물려줍니다 (`app/api/Dockerfile`). 이 두 줄을 지우고 아래 검증을 해 보면 `rc_tmp=1`(Permission denied)이 나옵니다.
- `capabilities.drop = ["ALL"]`: `NET_RAW`(raw socket, ARP spoofing) 등 기본 capability를 모두 제거합니다.
- `user = "10001:10001"`: 이미지의 `USER`와 별개로 태스크 정의에서도 강제합니다.

### 🧪 확인: 정말 쓰기가 막혔나?

ECS 문서의 Exec Considerations에는 다음 내용이 있습니다.
> *The SSM agent requires that the container file system can be written to ... making the root file system read-only using the `readonlyRootFilesystem` task definition parameter ... isn't supported.*
> *When a user runs commands on a container using ECS Exec, these commands are run as the `root` user ... even when you specify a user ID for the container.*

그래서 하드닝 적용 후에는 **Exec로 확인할 수 없습니다.** 먼저 실패하는 것을 직접 확인하세요.

```bash
TASK=$(aws ecs list-tasks --cluster $CLUSTER --service-name api --query 'taskArns[0]' --output text)
aws ecs execute-command --cluster $CLUSTER --task $TASK --container api --interactive --command "/bin/sh"
aws ecs describe-tasks --cluster $CLUSTER --tasks $TASK --query 'tasks[0].containers[?name==`api`].managedAgents'
```

대신 같은 태스크 정의를 **command override로 일회성 실행**해서 검증합니다.

```bash
SUBNETS=$(terraform -chdir=$WS_ROOT/infra/foundation output -json private_subnet_ids | jq -r 'join(",")')
SG=$(terraform -chdir=$WS_ROOT/infra/services output -raw api_security_group_id)

aws ecs run-task --cluster $CLUSTER --task-definition ecs-ws-api --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[$SUBNETS],securityGroups=[$SG]}" \
  --overrides '{"containerOverrides":[{"name":"api","command":["sh","-c","id; touch /app/pwned; echo rc_app=$?; touch /tmp/ok; echo rc_tmp=$?; grep Cap /proc/self/status"]}]}' \
  --started-by lab7 --query 'tasks[0].taskArn' --output text

# 1분쯤 뒤
aws logs tail /ecs/ecs-ws/api --since 5m | grep -E 'uid=|rc_|Cap'
```

기대 결과: `uid=10001`, `rc_app=1`(Read-only file system), `rc_tmp=0`, `CapEff: 0000000000000000`

❓ **생각해보기**
1. 하드닝과 디버깅 가능성(Exec)은 정면으로 충돌합니다. 운영 환경에서는 어떻게 할까요?
   (예: 평소에는 하드닝 + `enableExecuteCommand=false`, 장애 시에만 break-glass용 태스크 정의 리비전으로 일부 태스크 배포. 혹은 디버깅 도구를 뺀 distroless 이미지 + 필요할 때만 붙이는 디버그 사이드카)
2. Exec 세션은 컨테이너 `user`와 관계없이 **root**로 실행됩니다. Exec 권한이 있는 사람은 사실상 컨테이너 root입니다. 이 권한을 IAM으로 어떻게 관리해야 할까요? (7.6)

## 7.5 EC2 인스턴스 Role 탈취 차단 (Module 3에서 EC2를 사용한 경우)

`ECS_AWSVPC_BLOCK_IMDS=true` 덕분에 awsvpc 태스크는 인스턴스의 IMDS에 접근할 수 없습니다.

```bash
# api 를 잠시 EC2로 옮긴 뒤 (api_capacity = "ec2"), 태스크 안에서:
curl -s -m 3 http://169.254.169.254/latest/meta-data/ || echo "blocked"
```

> ⚠️ **실제로 겪은 부작용**: IMDS를 막으면 AWS SDK가 IMDS로 **리전**을 조회하는 fallback도 막힙니다.
> Fargate는 `AWS_REGION`/`AWS_DEFAULT_REGION`을 자동으로 넣어 주지만 EC2에서는 그렇지 않아서, 리전 환경변수가 없으면
> boto3가 `NoRegionError`로 실패합니다. 이 워크샵은 태스크 정의에 `AWS_DEFAULT_REGION`을 명시해서 해결합니다
> (`infra/services/task-definitions.tf`). 같은 앱이 Fargate에서는 되고 EC2에서만 죽는 전형적인 사례입니다.

❓ 이 설정이 없으면 컨테이너가 무엇을 얻을 수 있을까요? `AmazonEC2ContainerServiceforEC2Role`에 있는 권한을 확인해 보세요.

## 7.6 공급망 & 런타임 (토론)

| 영역 | 이 워크샵의 상태 | 프로덕션 권장 |
| --- | --- | --- |
| 이미지 태그 | `MUTABLE` | `IMMUTABLE` + 배포 파이프라인에서 digest 고정 |
| 이미지 스캔 | basic scan on push | Amazon Inspector enhanced scanning (OS + 언어 패키지, 지속 스캔) |
| 베이스 이미지 | `python:3.12-slim` + curl | distroless / 최소 이미지, 디버깅 도구 제거 |
| 런타임 위협 탐지 | 없음 | GuardDuty Runtime Monitoring (ECS Fargate/EC2) |
| Exec 권한 | Task Role 공통 부여 | IAM 조건(`ecs:container-name`, `aws:ResourceTag/*`)으로 사람과 서비스 범위 제한 |

예: 특정 태그가 붙은 태스크의 특정 컨테이너만 Exec를 허용하는 정책 (Exec 요청에서는 **클러스터와 태스크의 태그만** 평가됩니다. 서비스 태그는 `propagate_tags = "SERVICE"`로 태스크에 전파되어 있어야 합니다.)

```json
{
  "Effect": "Allow",
  "Action": "ecs:ExecuteCommand",
  "Resource": "arn:aws:ecs:ap-northeast-2:<account>:task/ecs-ws/*",
  "Condition": {
    "StringEquals": {
      "ecs:container-name": "api",
      "aws:ResourceTag/Project": "ecs-ws"
    }
  }
}
```

또, Exec를 거치지 않고 `ssm:StartSession`으로 태스크에 직접 세션을 열면 **감사 로그가 남지 않으므로**, 태스크 리소스(`arn:aws:ecs:*:*:task/*`)에 대한 `ssm:StartSession`은 Deny하는 것이 권장됩니다.

## ✅ 체크포인트

- [ ] 컨테이너 안에서 Task Role 자격증명을 얻을 수 있음을 확인했고, 그 영향 범위를 설명할 수 있다.
- [ ] 환경변수 방식 시크릿 주입의 노출 경로와 로테이션 한계를 설명할 수 있다.
- [ ] 하드닝 적용 후 Exec가 불가능해지는 것과, run-task로 read-only / non-root / capability 제거를 검증했다.

> 다음 Module 전에 Exec가 필요하므로 `enable_hardening = false`로 되돌리고 apply하세요.

---
➡️ 다음: [Module 8. GameDay](08-troubleshooting.md)
