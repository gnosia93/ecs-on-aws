# 정리 (Cleanup)

> 비용이 계속 발생합니다. 실습이 끝나면 **반드시** 진행하세요.

## 1. GameDay / 심화 코스 잔여물 정리

```bash
source scripts/env.sh

# Module 13: 멀티 리전을 진행했다면 먼저 13-multi-region.md 의 "13.6 정리" 를 수행

# Module 11
scripts/scale-lab.sh burst-down 2>/dev/null || true
scripts/scale-lab.sh ip-down    2>/dev/null || true

# Module 9 / Module 7 의 일회성 태스크
for sb in bench-base bench-fat bench-soci bench-ptc lab7; do
  for t in $(aws ecs list-tasks --cluster $CLUSTER --started-by $sb --query 'taskArns' --output text); do
    aws ecs stop-task --cluster $CLUSTER --task $t >/dev/null
  done
done

# Scenario 5 의 run-task
for t in $(aws ecs list-tasks --cluster $CLUSTER --started-by gameday-5 --query 'taskArns' --output text); do
  aws ecs stop-task --cluster $CLUSTER --task $t >/dev/null
done
```

## 2. services 스택 삭제

```bash
terraform -chdir=infra/services destroy
```

> Blue/Green 배포가 진행 중이면 서비스 삭제가 오래 걸릴 수 있습니다. 배포가 끝날 때까지 기다리거나 콘솔에서 배포를 중지하세요.

## 3. foundation 스택 삭제

```bash
terraform -chdir=infra/foundation destroy
```

- ECR 리포지토리는 `force_delete = true`라 이미지가 있어도 삭제됩니다.
- ASG는 `force_delete = true`라 scale-in 보호된 인스턴스가 있어도 삭제됩니다.
- Capacity Provider 삭제가 `RESOURCE_IN_USE`로 실패하면, 클러스터에 남은 태스크나 서비스가 있는지 확인하고 다시 실행하세요.

## 4. Terraform 밖에서 만든 리소스

```bash
# GameDay / Lab 에서 CLI 로 등록한 태스크 정의 리비전 (INACTIVE 처리 후 삭제)
for fam in ecs-ws-api ecs-ws-inventory ecs-ws-worker ecs-ws-batch-big ecs-ws-bench ecs-ws-ip-lab ecs-ws-burst; do
  for td in $(aws ecs list-task-definitions --family-prefix $fam --query 'taskDefinitionArns' --output text); do
    aws ecs deregister-task-definition --task-definition $td >/dev/null
  done
  # delete-task-definitions 는 호출당 최대 10개
  aws ecs list-task-definitions --family-prefix $fam --status INACTIVE --query 'taskDefinitionArns' --output text \
    | tr '\t' '\n' | grep . | xargs -n 10 aws ecs delete-task-definitions --task-definitions >/dev/null 2>&1
done

# Module 9: pull-through cache 가 자동 생성한 리포지토리 (foundation destroy 대상 아님)
for r in $(aws ecr describe-repositories --query 'repositories[?starts_with(repositoryName, `ecr-public/`)].repositoryName' --output text); do
  aws ecr delete-repository --repository-name $r --force >/dev/null && echo "deleted $r"
done

# Container Insights 가 자동 생성한 로그 그룹 (Terraform 관리 대상 아님)
aws logs delete-log-group --log-group-name /aws/ecs/containerinsights/ecs-ws/performance 2>/dev/null || true

# Lab 3 에서 바꾼 account setting 을 되돌리려면 (다른 워크로드에 영향이 없는지 확인 후)
# aws ecs put-account-setting-default --name awsvpcTrunking --value disabled
```

## 5. 확인

```bash
aws ecs list-clusters --query 'clusterArns[?contains(@, `ecs-ws`)]'
aws ec2 describe-nat-gateways --filter Name=tag:Project,Values=ecs-ws --query 'NatGateways[?State!=`deleted`].NatGatewayId'
aws elbv2 describe-load-balancers --query 'LoadBalancers[?LoadBalancerName==`ecs-ws`].LoadBalancerArn'
aws logs describe-log-groups --query 'logGroups[?contains(logGroupName, `ecs-ws`)].logGroupName'
```
