# Module 13. 멀티 리전 & 크로스 계정

> ⚠️ **테스트 필요**

## 목표

- **ECR 리전 간 복제**로 DR 리전에 이미지를 준비합니다.
- 같은 Terraform 코드를 **workspace**로 DR 리전에 배포합니다.
- **Global Accelerator**로 두 리전 ALB 앞에 고정 IP를 두고, 리전 장애 시 페일오버를 관찰합니다.
- 조직 구조에서 흔한 **크로스 계정 ECR** 패턴을 설계합니다.

> 💰 이 모듈은 리전 하나 분량의 인프라(NAT, ALB, Endpoint, 태스크)를 더 만듭니다. Global Accelerator에는 시간당 고정 요금과 데이터 전송 요금이 붙습니다. 실습이 끝나면 바로 정리하세요.

## 13.1 아키텍처

```
                    Global Accelerator (Anycast IP x2)
                      │                         │
     traffic dial 100 │                         │ traffic dial 100
                      ▼                         ▼
           ap-northeast-2 (primary)      ap-northeast-1 (DR)
           ALB → api/inventory/worker    ALB → api/inventory/worker
           ECR ecs-ws/* ── replication ──▶ ECR ecs-ws/*
           SQS / Secrets (리전별 독립)     SQS / Secrets (리전별 독립)
```

GA는 클라이언트를 **가장 가까운 정상 endpoint group**으로 보냅니다. ALB endpoint의 health는 ALB target health를 따르므로, primary의 api 태스크가 모두 사라지면 DR로 넘어갑니다.

## 13.2 ECR 복제 설정 (primary)

`infra/foundation/terraform.tfvars`

```hcl
ecr_replication_region = "ap-northeast-1"
```

```bash
terraform -chdir=infra/foundation apply
aws ecr describe-registry --query 'replicationConfiguration'
```

> 복제는 **설정 이후에 push된 이미지**부터 적용됩니다. 기존 `v1`은 복제되지 않으므로 새 태그로 다시 push합니다.

```bash
scripts/build-push.sh v5
aws ecr describe-images --region ap-northeast-1 --repository-name ecs-ws/api \
  --query 'imageDetails[].imageTags'
```

❓ 복제된 리포지토리는 DR 리전에 **자동으로 생성**됩니다. 그래서 DR foundation은 `create_ecr_repositories = false`로 리포지토리를 만들지 않습니다 (`infra/foundation/dr.tfvars.example`). 반대로 DR에서 Terraform이 같은 이름의 리포지토리를 먼저 만들면 어떤 문제가 생길까요? (스캔 설정, lifecycle policy, 리포지토리 정책을 누가 관리하나)

## 13.3 DR 리전 배포 (workspace)

```bash
cd infra/foundation
cp dr.tfvars.example dr.tfvars
terraform workspace new dr
terraform apply -var-file=dr.tfvars
cd ../services
terraform workspace new dr          # services 는 같은 이름의 foundation workspace state 를 읽는다
terraform apply -var image_tag=v5
cd ../..
```

`infra/services/versions.tf`의 `terraform_remote_state`가 `terraform.workspace`에 따라 state 경로를 고릅니다.

DR 환경 변수를 따로 로드합니다.

```bash
TF_WORKSPACE=dr source scripts/env.sh     # DR 의 CLUSTER / ALB
curl -s $ALB/ | jq
```

❓ **생각해보기**
1. DR의 `name`이 `ecs-ws-dr`인 이유는? (IAM Role 이름은 **글로벌** 리소스)
2. 두 리전의 SQS 큐와 Secrets Manager 시크릿은 서로 독립입니다. primary에 쌓여 있던 주문 메시지는 리전 장애 때 어떻게 될까요?
   (SQS는 리전 간 복제 기능이 없습니다. Secrets Manager는 multi-Region secret으로 복제할 수 있습니다.)
3. 이 앱은 상태가 SQS에만 있습니다. DB가 있었다면 RPO/RTO 목표에 따라 무엇을 골라야 할까요? (Aurora Global Database, DynamoDB Global Tables)

## 13.4 Global Accelerator

```bash
unset TF_WORKSPACE
terraform -chdir=infra/global init
terraform -chdir=infra/global apply
GA=$(terraform -chdir=infra/global output -raw global_dns)

for i in $(seq 1 20); do curl -s $GA/ | jq -r .az; done | sort | uniq -c
```

### 🧪 리전 장애 시뮬레이션

```bash
# 터미널 1: GA 로 계속 요청
while true; do echo "$(date +%T) $(curl -s -m 3 $GA/ | jq -r '.az // "ERR"')"; sleep 1; done

# 터미널 2: primary 의 api 를 0으로 (리전 장애 흉내)
source scripts/env.sh
aws ecs update-service --cluster $CLUSTER --service api --desired-count 0 >/dev/null
```

관찰할 것:
- AZ가 `ap-northeast-1*`으로 바뀌기까지 몇 초 걸리나요? 그 사이에 에러가 났나요?
- primary를 복구(`--desired-count 2`)하면 언제 되돌아오나요?

```bash
aws ecs update-service --cluster $CLUSTER --service api --desired-count 2 >/dev/null
```

### 계획된 전환 (traffic dial)

```bash
terraform -chdir=infra/global apply -var primary_traffic_dial=0    # 유지보수: primary 로 0%
terraform -chdir=infra/global apply -var primary_traffic_dial=100
```

❓ **심화 질문**
1. Route 53 failover 레코드 방식과 비교해 보세요. DNS TTL, 클라이언트 DNS 캐시, 고정 IP 필요성(방화벽 allowlist)
2. DR 리전의 태스크를 평소에 **최소 수량**으로 두면 비용은 줄지만, 페일오버 순간 트래픽 전체를 받아야 합니다. DR 서비스의 오토스케일링(Module 4)과 Fargate 쿼터(Module 11)는 충분할까요? **"pilot light" vs "warm standby"** 관점에서 토론하세요.
3. DR 리전의 이미지는 primary ECR에 의존하지 않습니다. 그럼 **CI/CD 파이프라인**이 primary 리전에만 있으면 무엇이 문제일까요?

## 13.5 크로스 계정 ECR (설계 토론)

일반적인 조직 구조는 **공유 서비스(빌드) 계정**에 ECR이 있고, 워크로드 계정들이 이미지를 pull하는 형태입니다.

```
Build account (111111111111)          Workload account (222222222222)
  ECR ecs-ws/api  ◀──── pull ────────  ECS task execution role
  리포지토리 정책: 222222222222 허용      ecr:GetAuthorizationToken (자기 계정)
                                         ecr:BatchGetImage / GetDownloadUrlForLayer (상대 리포)
```

**1) 빌드 계정: 리포지토리 정책**

```json
{
  "Version": "2012-10-17",
  "Statement": [{
    "Sid": "AllowWorkloadPull",
    "Effect": "Allow",
    "Principal": { "AWS": "arn:aws:iam::222222222222:root" },
    "Action": ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"],
    "Condition": {
      "StringLike": { "aws:PrincipalArn": "arn:aws:iam::222222222222:role/*-task-execution" }
    }
  }]
}
```

조직 전체에 열려면 `aws:PrincipalOrgID` 조건을 쓸 수 있습니다.

**2) 워크로드 계정: execution role** 은 `AmazonECSTaskExecutionRolePolicy`로 충분합니다 (리소스 `*`). 대신 **SCP나 permission boundary**로 허용 레지스트리를 제한하는 것이 좋습니다.

**3) KMS로 암호화된 리포지토리**라면 KMS key policy에도 워크로드 계정 execution role의 `kms:Decrypt`를 허용해야 합니다. 빠뜨리기 쉬운 부분입니다.

❓ **생각해보기**
- 크로스 계정 pull을 쓰면 pull-through cache(Module 9)나 리전 복제(13.2)와는 어떻게 조합될까요? ECR 복제는 **크로스 계정**도 지원합니다 (대상 레지스트리에 registry permission 필요).
- "어떤 이미지가 프로덕션 계정에서 실행될 수 있는가"를 강제하려면? (이미지 서명 검증, 빌드 계정 ECR만 허용하는 SCP)

## 13.6 정리 (이 모듈만)

```bash
terraform -chdir=infra/global destroy

cd infra/services   && terraform workspace select dr && terraform destroy -var image_tag=v5 && terraform workspace select default && cd ../..
cd infra/foundation && terraform workspace select dr && terraform destroy -var-file=dr.tfvars && terraform workspace select default && cd ../..

# 복제된 DR 리전 ECR 리포지토리 (Terraform 관리 대상 아님)
for r in api inventory worker log-router fat-api; do
  aws ecr delete-repository --region ap-northeast-1 --repository-name ecs-ws/$r --force >/dev/null 2>&1 && echo "deleted ecs-ws/$r"
done

# primary 복제 설정 해제: terraform.tfvars 에서 ecr_replication_region 을 지우고
terraform -chdir=infra/foundation apply
```

## ✅ 체크포인트

- [ ] 새로 push한 이미지가 DR 리전 ECR에 복제된 것을 확인했다.
- [ ] 같은 Terraform 코드를 workspace로 DR 리전에 배포했다.
- [ ] Global Accelerator 뒤에서 primary 장애 시 DR로 넘어가는 시간을 측정했다.

---
➡️ 다음: [정리](99-cleanup.md)
