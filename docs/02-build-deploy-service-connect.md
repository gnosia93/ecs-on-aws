# Module 2. 빌드 · 배포 · Service Connect (Level 300)

## 목표

- 이미지를 빌드해 ECR에 push하고, 3개 서비스(api, inventory, worker)를 배포합니다.
- 태스크 **라이프사이클 상태 전이**와 **롤링 배포 소요 시간**을 결정하는 요소를 이해합니다.
- Service Connect가 내부적으로 어떻게 동작하는지(Envoy, `/etc/hosts`, 메트릭) 직접 확인합니다.

## 2.1 이미지 빌드 & Push

```bash
cd "$WS_ROOT"
scripts/build-push.sh v1
```

스크립트는 `docker buildx build --platform <foundation의 cpu_architecture>`로 4개 이미지(api, inventory, worker, log-router)를 빌드해 push합니다.

> `--provenance=false`를 쓰는 이유: buildx의 기본 provenance attestation이 켜져 있으면 ECR에 manifest **list**가 올라가고, 콘솔에 `unknown/unknown` 플랫폼 항목이 추가로 보입니다. 실습에서 혼동을 피하려고 껐습니다.

## 2.2 서비스 배포

```bash
cd infra/services
cp terraform.tfvars.example terraform.tfvars   # image_tag = "v1"
terraform init
terraform apply
```

다른 터미널에서 배포 과정을 관찰하세요.

```bash
source scripts/env.sh
scripts/watch-service.sh api
```

배포가 끝나면 다음을 확인합니다.

```bash
curl -s "$ALB/" | jq              # 어떤 태스크/AZ 가 응답했는지
curl -s "$ALB/products" | jq      # api -> inventory (Service Connect)
for i in $(seq 1 10); do curl -s "$ALB/" | jq -r .az; done | sort | uniq -c
```

## 2.3 🔍 Deep Dive: 태스크 라이프사이클

```
PROVISIONING ─▶ PENDING ─▶ ACTIVATING ─▶ RUNNING ─▶ DEACTIVATING ─▶ STOPPING ─▶ DEPROVISIONING ─▶ STOPPED
 (ENI 생성/연결,   (이미지 pull,  (ALB 등록,       │        (ALB deregister,   (SIGTERM →      (ENI 분리/삭제)
  EC2 CAS 대기)     시크릿 주입)   SC 등록)          │         draining 대기)     stopTimeout →
                                                    │                            SIGKILL)
```

🧪 **실험**: 태스크 하나를 직접 멈추고 상태 전이와 소요 시간을 기록하세요.

```bash
TASK=$(aws ecs list-tasks --cluster $CLUSTER --service-name api --query 'taskArns[0]' --output text)
aws ecs stop-task --cluster $CLUSTER --task $TASK --reason "lab2 experiment" >/dev/null
for i in $(seq 1 30); do
  aws ecs describe-tasks --cluster $CLUSTER --tasks $TASK \
    --query 'tasks[0].[lastStatus,desiredStatus,stopCode,stoppedReason]' --output text
  sleep 3
done
```

❓ **생각해보기**: `DEACTIVATING`에 머무는 시간은 무엇이 결정할까요? `infra/services/alb.tf`의 `deregistration_delay`를 확인하세요. 기본값은 **300초**입니다.

### 태스크 내부 구성 확인

```bash
aws ecs describe-tasks --cluster $CLUSTER --tasks \
  $(aws ecs list-tasks --cluster $CLUSTER --service-name api --query 'taskArns[0]' --output text) \
  --query 'tasks[0].{containers:containers[].{name:name,image:image,digest:imageDigest,health:healthStatus},eni:attachments[0].details}'
```

- 태스크 정의에 없는 **`ecs-service-connect-xxxx`** 컨테이너가 보입니다. 이게 ECS가 주입한 Envoy 프록시입니다.
- `imageDigest`: ECS는 배포 시점에 태그를 **digest로 고정**합니다. 그래서 같은 태그(`v1`)를 덮어써도 같은 deployment 안에서 새로 뜨는 태스크는 원래 digest를 씁니다 (*software version consistency*).

## 2.4 🔍 Deep Dive: 롤링 배포는 왜 느린가

api 서비스 설정은 `minimumHealthyPercent=100`, `maximumPercent=200`, desired 2입니다.

```
t0   새 태스크 2개 PROVISIONING (max 200% → 최대 4개)
     + 이미지 pull + 앱 기동
t1   ALB health check 통과: interval 10s × healthy_threshold 2 = 최소 20s
t2   구 태스크 2개 deregister → deregistration_delay (30s)
t3   SIGTERM → 앱 graceful shutdown (uvicorn 20s 이내) → STOPPED
```

🧪 **실험**: `force-new-deployment`를 실행하고, 서비스 이벤트의 타임스탬프로 각 구간이 얼마나 걸렸는지 측정하세요.

```bash
aws ecs update-service --cluster $CLUSTER --service api --force-new-deployment >/dev/null
aws ecs wait services-stable --cluster $CLUSTER --services api && date
aws ecs describe-services --cluster $CLUSTER --services api \
  --query 'services[0].events[:8].[createdAt,message]' --output text
```

❓ `deregistration_delay`를 300(기본값)으로 되돌리면 배포 시간이 얼마나 늘어날까요? 반대로 0으로 줄이면 무엇이 위험할까요? (장시간 요청, keep-alive 커넥션)

## 2.5 🔍 Deep Dive: Service Connect

| | Service Connect | Service Discovery (Cloud Map DNS) | Internal ALB |
| --- | --- | --- | --- |
| 이름 해석 | 클라이언트 태스크 내부 (`/etc/hosts` → 로컬 프록시) | Route 53 private DNS (A/SRV) | ALB DNS |
| 로드밸런싱 | 클라이언트 측 Envoy (outlier detection, retry) | DNS 라운드로빈 (TTL과 클라이언트 캐시 영향) | ALB |
| 메트릭 | 서비스 간 요청 수, 5xx, 지연 (CloudWatch) | 없음 | ALB 메트릭 |
| 비용 | 사이드카 CPU/메모리 | 거의 없음 | ALB 시간당 + LCU |
| ECS 밖에서 호출 | ❌ (Service Connect가 켜진 ECS 태스크만) | ✅ | ✅ |

### 직접 확인 (ECS Exec)

```bash
TASK=$(aws ecs list-tasks --cluster $CLUSTER --service-name api --query 'taskArns[0]' --output text)
aws ecs execute-command --cluster $CLUSTER --task $TASK --container api --interactive --command "/bin/sh"
```

컨테이너 안에서 다음을 실행합니다.

```sh
cat /etc/hosts                 # inventory 가 어떤 IP로 매핑되어 있나?
curl -s inventory:8080/stock   # Service Connect 경유
curl -sv inventory:8080/stock 2>&1 | grep -i -E 'server|x-envoy'   # Envoy 가 응답 헤더를 붙이는가?
exit
```

❓ **생각해보기**
1. `/etc/hosts`에 있는 `inventory` IP는 inventory 태스크의 실제 IP일까요? 아니라면 어디로 가는 걸까요?
2. inventory 태스크가 새로 배포되어 IP가 바뀌어도 api 쪽 DNS 캐시 문제가 생기지 않는 이유는 무엇일까요?
3. inventory Security Group에는 **api SG → 8080**만 열려 있습니다. Envoy가 중간에 있는데도 이 규칙이 충분한 이유는? (Module 8 시나리오 7과 연결됩니다.)

### Service Connect 메트릭

CloudWatch 콘솔 → Metrics → **AWS/ECS** → `ClusterName, DiscoveryName, ServiceName`(또는 `TargetDiscoveryName`) 차원에서 `RequestCount`, `HTTPCode_Target_5XX_Count`, `TargetResponseTime`을 확인하세요.

```bash
python3 scripts/loadgen.py --url "$ALB/products" --concurrency 10 --duration 120
```

## ✅ 체크포인트

- [ ] `curl $ALB/products`가 inventory 데이터와 `db_configured: true`를 반환한다.
- [ ] api 태스크 안에서 `/etc/hosts`의 Service Connect 엔트리를 확인했다.
- [ ] 롤링 배포의 구간별 시간을 측정했고, 무엇이 지배적인지 설명할 수 있다.

---
➡️ 다음: [Module 3. Capacity & Placement](03-capacity-placement.md)
