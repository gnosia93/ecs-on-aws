# Module 0. 사전 준비

## 0.1 도구

| 도구 | 버전 | 확인 |
| --- | --- | --- |
| AWS CLI | v2 | `aws --version` |
| Session Manager Plugin | 최신 | `session-manager-plugin --version` (ECS Exec 에 필요) |
| Terraform | >= 1.6 | `terraform version` |
| Docker + buildx | 최신 | `docker buildx version` |
| jq | 1.6+ | `jq --version` |
| Python | 3.10+ | `python3 --version` (부하 생성기) |

> **Apple Silicon / Graviton 에서 빌드하는 경우**: 기본 아키텍처는 `X86_64`입니다. `buildx`가 QEMU로 크로스 빌드하므로 느릴 수 있습니다.
> Graviton으로 실습하려면 Module 1에서 `cpu_architecture = "ARM64"`, `ec2_instance_type = "m7g.large"`로 바꾸세요.
> (Fargate Spot의 ARM64 지원 여부는 리전과 시점에 따라 다를 수 있으니 공식 문서를 확인하세요. Lab 3의 Spot 실습은 X86_64 기준으로 작성했습니다.)

## 0.2 권한

실습 계정에는 다음 서비스의 생성·삭제 권한이 필요합니다. 워크샵 전용 계정에서 `AdministratorAccess`로 진행하는 것을 권장합니다.

ECS, EC2(VPC/ASG/LaunchTemplate), ELBv2, ECR, IAM(Role/Policy/InstanceProfile), CloudWatch(Logs/Alarms), SQS, Secrets Manager, KMS, Lambda, Cloud Map, Application Auto Scaling, SSM

```bash
aws sts get-caller-identity
```

## 0.3 계정 사전 점검

```bash
# ECS 서비스 연결 역할 (처음 ECS를 쓰는 계정이면 없을 수 있음)
aws iam get-role --role-name AWSServiceRoleForECS >/dev/null 2>&1 \
  || aws iam create-service-linked-role --aws-service-name ecs.amazonaws.com

# Fargate On-Demand / Spot vCPU 쿼터 확인 (Lab 4 에서 최대 ~20 태스크까지 늘어남)
aws service-quotas list-service-quotas --service-code fargate \
  --query 'Quotas[].{name:QuotaName,value:Value}' --output table

# 현재 계정의 ECS account setting (Lab 3 에서 awsvpcTrunking 을 다룸)
aws ecs list-account-settings --effective-settings --output table
```

## 0.4 저장소 받기

```bash
git clone <this-repo> ecs-on-aws && cd ecs-on-aws
```

## 0.5 쉘 주의 사항 (zsh)

zsh에서는 `$TAG:latest`처럼 변수 바로 뒤에 `:`를 붙이면 `:l`(소문자), `:h`(head) 같은 **수정자로 해석**됩니다.
이 가이드는 모든 명령에서 `${VAR}:` 형태를 사용합니다. 직접 명령을 작성할 때도 이렇게 쓰세요.

---
➡️ 다음: [Module 1. Foundation](01-foundation.md)
