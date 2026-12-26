# Amazon ECS Deep Dive Workshop (Level 300–400)

ECS를 이미 써 본 엔지니어(서비스, 태스크 정의, ALB 연동을 직접 만들어 본 수준)를 위한 **심화 실습 워크샵**입니다.
"어떻게 띄우는가"보다 **"내부에서 무슨 일이 일어나는가, 장애가 나면 어디를 보는가, 어떤 트레이드오프를 선택하는가"**에 집중합니다.

## 대상 & 사전 지식

| 항목 | 기대 수준 |
| --- | --- |
| ECS | Task Definition / Service / Cluster 개념, Fargate로 서비스를 배포해 본 경험 |
| AWS | VPC, Security Group, ALB, IAM Role/Policy |
| 도구 | Terraform 기본 사용법, Docker 이미지 빌드, AWS CLI, `jq` |

## 아키텍처

```mermaid
flowchart LR
  user((Client)) -->|":80 prod / :8080 test"| ALB
  subgraph VPC
    subgraph Private Subnets
      ALB -->|blue / green TG| API["api (FastAPI)<br/>Fargate · Fargate Spot · EC2"]
      API -->|"Service Connect<br/>http://inventory:8080"| INV["inventory<br/>(Secrets Manager 주입)"]
      API -->|SendMessage| SQS[(SQS orders<br/>+ DLQ)]
      SQS --> WRK["worker<br/>Fargate Spot · Task Protection"]
      HOOK["Lambda<br/>B/G lifecycle hook"] -.->|":8080 검증"| ALB
    end
    VPCE["VPC Endpoints<br/>ECR · S3 · Logs · SSM · Secrets"]
  end
  ASG["EC2 ASG<br/>(Capacity Provider + CAS)"] -.-> API
  CW["CloudWatch<br/>Container Insights · Logs · Alarms"]
```

## 아젠다 (총 약 6–7시간)

| # | 모듈 | 레벨 | 시간 | 핵심 주제 |
| --- | --- | --- | --- | --- |
| 0 | [사전 준비](docs/00-setup.md) | - | 20m | 도구, 권한, 비용 |
| 1 | [Foundation 배포 & 클러스터 해부](docs/01-foundation.md) | 300 | 40m | VPC Endpoint, Capacity Provider, Cluster Auto Scaling 내부 동작 |
| 2 | [빌드 · 배포 · Service Connect](docs/02-build-deploy-service-connect.md) | 300 | 50m | 태스크 라이프사이클, 롤링 배포 타이밍, Envoy 기반 서비스 간 통신 |
| 3 | [Capacity & Placement](docs/03-capacity-placement.md) | 300–400 | 50m | base/weight 계산, Fargate Spot, EC2 CAS, ENI Trunking, binpack vs spread |
| 4 | [Auto Scaling 심화](docs/04-autoscaling.md) | 400 | 45m | Backlog-per-task metric math, Task Scale-in Protection |
| 5 | [Observability & Debugging](docs/05-observability.md) | 300–400 | 45m | Container Insights(enhanced), FireLens 커스텀 필터, ECS Exec, Task Metadata |
| 6 | [배포 전략](docs/06-deployments.md) | 400 | 60m | Circuit Breaker vs Alarm 롤백, ECS Native Blue/Green + Lifecycle Hook |
| 7 | [보안 하드닝](docs/07-security.md) | 400 | 40m | Execution vs Task Role, Confused Deputy, Secrets, Read-only FS, IMDS 차단 |
| 8 | [GameDay: 장애 분석](docs/08-troubleshooting.md) | 400 | 60m | 7가지 장애 시나리오 원인 분석 & 복구 |
| 9 | [정리](docs/99-cleanup.md) | - | 10m | 리소스 삭제 |

## 저장소 구조

```
.
├── app/
│   ├── api/            # FastAPI: ALB 진입점, Service Connect 클라이언트, SQS 발행, 부하/장애 주입 엔드포인트
│   ├── inventory/      # FastAPI: Service Connect 서버, Secrets Manager 주입
│   ├── worker/         # SQS consumer: graceful shutdown + task scale-in protection
│   └── log-router/     # aws-for-fluent-bit + 커스텀 필터 (FireLens)
├── infra/
│   ├── foundation/     # VPC, VPC Endpoints, ECR, ECS Cluster, EC2 Capacity Provider, ALB
│   └── services/       # Task Definitions, Services, IAM, SQS, Auto Scaling, Blue/Green hook
├── scripts/            # env.sh, build-push.sh, loadgen.py, watch-service.sh
├── scenarios/          # GameDay 장애 주입(break.sh) / 복구(reset.sh)
└── docs/               # 실습 가이드
```

## 진행 방식

- 인프라는 **Terraform 두 개 스택**으로 나뉩니다. `foundation`은 한 번만 배포하고, 각 Lab은 `infra/services/terraform.tfvars`의 변수를 바꾸고 `apply`하면서 진행합니다.
- 각 Lab의 **🔍 Deep Dive**는 내부 동작 설명, **🧪 실험**은 직접 관찰할 것, **❓ 생각해보기**는 토론용 질문입니다.
- 문서의 수치(ENI 한도, 메트릭 지연 등)는 작성 시점 기준입니다. 리전과 시점에 따라 다를 수 있으니 공식 문서로 다시 확인하세요.

## 예상 비용

`ap-northeast-2` 기준으로 대략 **시간당 USD 1–2** 수준입니다 (NAT Gateway, Interface Endpoint 6개 × 2AZ, ALB, Fargate 태스크 5–10개, Lab 3의 EC2 인스턴스).
실습이 끝나면 반드시 [정리](docs/99-cleanup.md)를 진행하세요.
