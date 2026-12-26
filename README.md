# Amazon ECS Deep Dive Workshop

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

## 아젠다

Module 0–8은 **기본 코스**(약 6–7시간), Module 9–13은 **심화 코스**(약 5시간)입니다. 심화 코스는 기본 코스의 인프라 위에서 진행하며, 모듈끼리는 독립적이라 골라서 할 수 있습니다.

### 기본 코스

| # | 모듈 | 시간 | 핵심 주제 |
| --- | --- | --- | --- |
| 0 | [사전 준비](docs/00-setup.md) | 20m | 도구, 권한, 비용 |
| 1 | [Foundation 배포 & 클러스터 해부](docs/01-foundation.md) | 40m | VPC Endpoint, Capacity Provider, Cluster Auto Scaling 내부 동작 |
| 2 | [빌드 · 배포 · Service Connect](docs/02-build-deploy-service-connect.md) | 50m | 태스크 라이프사이클, 롤링 배포 타이밍, Envoy 기반 서비스 간 통신 |
| 3 | [Capacity & Placement](docs/03-capacity-placement.md) | 50m | base/weight 계산, Fargate Spot, EC2 CAS, ENI Trunking, binpack vs spread |
| 4 | [Auto Scaling 심화](docs/04-autoscaling.md) | 45m | Backlog-per-task metric math, Task Scale-in Protection |
| 5 | [Observability & Debugging](docs/05-observability.md) | 45m | Container Insights(enhanced), FireLens 커스텀 필터, ECS Exec, Task Metadata |
| 6 | [배포 전략](docs/06-deployments.md) | 60m | Circuit Breaker vs Alarm 롤백, ECS Native Blue/Green + Lifecycle Hook |
| 7 | [보안 하드닝](docs/07-security.md) | 40m | Execution vs Task Role, Confused Deputy, Secrets, Read-only FS, IMDS 차단 |
| 8 | [GameDay: 장애 분석](docs/08-troubleshooting.md) | 60m | 7가지 장애 시나리오 원인 분석 & 복구 |

### 심화 코스

| # | 모듈 | 시간 | 핵심 주제 |
| --- | --- | --- | --- |
| 9 | [태스크 기동 성능 & SOCI](docs/09-startup-performance.md) | 50m | 기동 구간별 측정, 대형 이미지, SOCI lazy loading, ECR pull-through cache |
| 10 | [EC2 호스트 내부](docs/10-host-internals.md) | 60m | ECS Agent / ecs-init, pause 컨테이너와 netns, cgroup v2 스로틀링, Agent 단절 |
| 11 | [규모와 한계](docs/11-scale-limits.md) | 50m | 서브넷 IP 고갈, API throttling, 대량 배포와 maximumPercent, 쿼터 |
| 12 | [Service Connect 심화](docs/12-service-connect-deep-dive.md) | 50m | outlier detection, timeout 계층, cross-AZ 트래픽, draining |
| 13 | [멀티 리전 & 크로스 계정](docs/13-multi-region.md) ⚠️ 테스트 필요 | 70m | ECR 복제, workspace 기반 DR 배포, Global Accelerator 페일오버, 크로스 계정 ECR |
| - | [정리](docs/99-cleanup.md) | 15m | 리소스 삭제 |

## 저장소 구조

```
.
├── app/
│   ├── api/            # FastAPI: ALB 진입점, Service Connect 클라이언트, SQS 발행, 부하/장애 주입 엔드포인트
│   ├── inventory/      # FastAPI: Service Connect 서버, Secrets Manager 주입
│   ├── worker/         # SQS consumer: graceful shutdown + task scale-in protection
│   ├── log-router/     # aws-for-fluent-bit + 커스텀 필터 (FireLens)
│   └── fat-api/        # 대형 레이어를 얹은 api 이미지 (기동 성능 / SOCI 실습)
├── infra/
│   ├── foundation/     # VPC, VPC Endpoints, ECR, ECS Cluster, EC2 Capacity Provider, ALB
│   ├── services/       # Task Definitions, Services, IAM, SQS, Auto Scaling, Blue/Green hook
│   └── global/         # Global Accelerator (멀티 리전)
├── scripts/            # env.sh, build-push.sh, loadgen.py, watch-service.sh,
│                       # task-timeline.py, startup-bench.sh, soci-index.sh, scale-lab.sh, api-throttle.py
├── scenarios/          # GameDay 장애 주입(break.sh) / 복구(reset.sh)
├── slides/             # 이론 강의 자료 (ecs-deep-dive-theory.pptx, 생성 스크립트 build_deck.py)
└── docs/               # 실습 가이드
```

## 진행 방식

- 인프라는 **Terraform 스택**(foundation, services, 멀티 리전용 global)으로 나뉩니다. `foundation`은 한 번만 배포하고, 각 Lab은 `infra/services/terraform.tfvars`의 변수를 바꾸고 `apply`하면서 진행합니다.
- 각 Lab의 **🔍 Deep Dive**는 내부 동작 설명, **🧪 실험**은 직접 관찰할 것, **❓ 생각해보기**는 토론용 질문입니다.
- 워크샵이 어떤 깊이를 목표로 하는지는 [학습 수준 정의](docs/levels.md)를 참고하세요.
- 문서의 수치(ENI 한도, 메트릭 지연 등)는 작성 시점 기준입니다. 리전과 시점에 따라 다를 수 있으니 공식 문서로 다시 확인하세요.

## 예상 비용

`ap-northeast-2` 기준으로 기본 코스는 대략 **시간당 USD 1–2** 수준입니다 (NAT Gateway, Interface Endpoint 6개 × 2AZ, ALB, Fargate 태스크 5–10개, Lab 3의 EC2 인스턴스).
심화 코스의 Module 11(태스크 수십 개)과 Module 13(리전 하나 추가 + Global Accelerator)은 실험하는 동안 비용이 더 듭니다.
실습이 끝나면 반드시 [정리](docs/99-cleanup.md)를 진행하세요.
