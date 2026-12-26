# Module 9. 태스크 기동 성능 & SOCI

## 목표

- 태스크 기동 시간을 **구간별(provision / pull / start)**로 측정하고 병목을 찾습니다.
- Fargate에서 이미지 크기가 기동 시간에 미치는 영향을 숫자로 확인합니다.
- **SOCI (Seekable OCI) lazy loading**으로 대형 이미지의 기동 시간을 줄여 봅니다.
- **ECR pull-through cache**로 public 이미지를 private 경로로 가져옵니다.

> 왜 중요한가: 오토스케일링(Module 4)이 반응하는 속도는 결국 **"새 태스크가 트래픽을 받기까지 걸리는 시간"**에 묶여 있습니다.
> 스케일아웃 정책을 아무리 공격적으로 잡아도, 태스크 기동에 90초가 걸리면 그 90초 동안의 burst는 기존 태스크가 다 받아야 합니다.

## 9.1 구간 정의

`scripts/task-timeline.py`는 `describe-tasks`의 타임스탬프로 구간을 계산합니다.

| 구간 | 타임스탬프 | 무엇이 걸리나 |
| --- | --- | --- |
| provision | `createdAt → pullStartedAt` | Fargate 용량 확보, **ENI 생성과 attach**, (EC2라면 CAS 대기) |
| pull | `pullStartedAt → pullStoppedAt` | 모든 컨테이너 이미지 다운로드와 압축 해제 (사이드카 포함) |
| start | `pullStoppedAt → startedAt` | 컨테이너 생성, `dependsOn` 순서대로 시작, Service Connect Envoy 기동 |

`startedAt` 이후에도 **앱 초기화 → 컨테이너 헬스체크 → ALB 헬스체크 통과**가 더 남아 있습니다. 이 부분은 Module 2에서 측정했습니다.

## 9.2 기준선: 일반 이미지

```bash
source scripts/env.sh
API_REPO=$(terraform -chdir=infra/foundation output -json ecr_repository_urls | jq -r '.api')

scripts/startup-bench.sh "${API_REPO}:v1" 5 base
```

## 9.3 대형 이미지 (모델 파일 1GB 시뮬레이션)

`app/fat-api/Dockerfile`은 api 이미지 위에 **압축되지 않는 1GB 랜덤 레이어**를 얹습니다. 앱은 기동할 때 이 파일을 읽지 않습니다.
ML 모델 가중치나 대형 런타임을 이미지에 함께 넣은 상황과 같습니다.

```bash
scripts/build-push.sh v1 fat-api           # 업로드에 수 분 걸림. 회선이 느리면 FAT_SIZE_MB=512
FAT_REPO=$(terraform -chdir=infra/foundation output -json ecr_repository_urls | jq -r '."fat-api"')

scripts/startup-bench.sh "${FAT_REPO}:v1" 5 fat
```

❓ **생각해보기**
1. `pull` 구간이 이미지 크기에 비례하나요? 비례하지 않는다면 다른 요인은 무엇일까요? (레이어 압축 해제는 CPU 바운드입니다. 태스크 CPU 크기를 바꿔서 실험해 보세요.)
2. 같은 이미지로 태스크 5개를 동시에 띄우면 두 번째부터 빨라지나요? Fargate는 태스크마다 **새 microVM**이라서 이미지 캐시가 없습니다. EC2에서는 어떨까요? (`ECS_IMAGE_PULL_BEHAVIOR`, Module 1)

## 9.4 SOCI lazy loading

SOCI는 이미지 레이어의 **목차(zTOC)**를 미리 만들어 둡니다. 그러면 런타임이 레이어 전체를 받기 전에 컨테이너를 시작하고, 필요한 파일만 그때그때 가져옵니다.
Fargate는 이미지에 SOCI index가 있으면 **자동으로** lazy loading을 사용합니다. 태스크 정의는 바꿀 필요가 없습니다.

### 인덱스 생성

```bash
scripts/soci-index.sh "${FAT_REPO}:v1"     # -> ${FAT_REPO}:v1-soci
```

스크립트는 Linux 컨테이너 안에서 다음을 수행합니다 (containerd 불필요).

```
skopeo copy  docker://<repo>:v1   oci-archive:src.tar
soci convert --standalone src.tar dst.tar        # SOCI Index Manifest v2
skopeo copy  oci-archive:dst.tar  docker://<repo>:v1-soci
```

결과를 확인합니다. image index 안에 `artifactType = application/vnd.amazon.soci.index.v2+json` 항목이 있어야 합니다.

```bash
aws ecr batch-get-image --repository-name ecs-ws/fat-api --image-ids imageTag=v1-soci \
  --accepted-media-types application/vnd.oci.image.index.v1+json \
  --query 'images[0].imageManifest' --output text | jq '.manifests[] | {mediaType, artifactType, platform}'
```

> soci는 기본적으로 **10 MiB 미만 레이어**에는 zTOC를 만들지 않습니다 (`SOCI_MIN_LAYER`로 조절). 작은 레이어는 그냥 받는 게 더 빠르기 때문입니다.

### 비교

```bash
scripts/startup-bench.sh "${FAT_REPO}:v1-soci" 5 soci
```

| 측정 | base | fat | fat + SOCI |
| --- | --- | --- | --- |
| pull p50 | | | |
| total p50 | | | |

> 📏 참고 실측치 (ap-northeast-2, 0.5 vCPU / 1 GiB, 태스크 5개 p50). 환경에 따라 다르니 직접 측정한 값과 비교하세요.
>
> | | base | fat (1 GB) | fat + SOCI |
> | --- | --- | --- | --- |
> | pull | 4.3s | 28.3s | 2.8s |
> | total | 18.2s | 42.6s | 14.3s |
>
> `start` 구간이 `-0.2s`처럼 음수로 나올 때가 있습니다. `pullStoppedAt`과 `startedAt`을 서로 다른 컴포넌트가 기록하기 때문에 생기는 오차이니 0으로 보면 됩니다.

❓ **심화 질문**
1. SOCI가 기동 시간은 줄여 주지만, 앱이 **기동 직후 그 1GB 파일을 전부 읽는다면** 어떻게 될까요? 전체 소요 시간과 첫 요청 지연에 어떤 영향이 있을까요?
2. SOCI index는 이미지 digest에 묶여 있습니다. CI 파이프라인의 어느 단계에서 만들어야 할까요? (빌드 → **SOCI convert** → 서명 → 배포. 서명/검증 도구가 index를 어떻게 다루는지도 확인하세요.)
3. 같은 문제를 푸는 다른 방법들과 비교해 보세요. 대형 파일은 이미지 밖(S3 / EFS)에 두고 기동 후 받기, 멀티스테이지 빌드로 레이어 줄이기, 레이어 순서 최적화(자주 바뀌는 레이어를 위로)

## 9.5 ECR pull-through cache

`infra/foundation/ecr.tf`의 `aws_ecr_pull_through_cache_rule`은 다음 경로를 만듭니다.

```
<account>.dkr.ecr.<region>.amazonaws.com/ecr-public/<path>  ⇢  public.ecr.aws/<path>
```

```bash
REG=$(terraform -chdir=infra/foundation output -raw ecr_registry)
scripts/startup-bench.sh "${REG}/ecr-public/docker/library/busybox:stable" 3 ptc

# 첫 pull 이후 캐시 리포지토리가 자동 생성됨
aws ecr describe-repositories --query 'repositories[?starts_with(repositoryName, `ecr-public/`)].repositoryName'
```

❓ **생각해보기**
- 첫 pull에는 execution role에 `ecr:CreateRepository`와 `ecr:BatchImportUpstreamImage`가 필요합니다 (`infra/services/iam.tf`). 왜 "pull"인데 "create" 권한이 필요할까요?
- Docker Hub를 upstream으로 쓸 때 pull-through cache가 해결해 주는 운영 문제는 무엇일까요? (익명 pull rate limit, upstream 장애, NAT 비용)
- 캐시된 이미지는 upstream이 바뀌면 언제 갱신될까요? 공급망 보안 관점에서 장점과 위험을 함께 생각해 보세요.

## ✅ 체크포인트

- [ ] 기동 시간을 provision / pull / start로 나눠 측정했고, 어느 구간이 지배적인지 설명할 수 있다.
- [ ] SOCI index가 포함된 이미지를 만들었고, 기동 시간 차이를 표로 정리했다.
- [ ] pull-through cache로 public 이미지를 private 경로로 받았다.

---
➡️ 다음: [Module 10. EC2 호스트 내부](10-host-internals.md)
