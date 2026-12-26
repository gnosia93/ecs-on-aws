#!/usr/bin/env bash
# Lab 8 GameDay: 장애 주입 스크립트
#   사용법: scenarios/break.sh <1-7>
#   복구  : 원인을 찾은 뒤 scenarios/reset.sh (Terraform 으로 drift 복구)
#
# 스크립트 내용을 먼저 읽지 말고 증상부터 관찰해 보세요 :)
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/scripts/env.sh" >/dev/null
TMP="$(mktemp -d)"
trap 'rm -rf "$TMP"' EXIT

svc_td() {
  aws ecs describe-services --cluster "$CLUSTER" --services "$1" \
    --query 'services[0].taskDefinition' --output text
}

# 현재 서비스의 태스크 정의를 복제 -> jq 필터 적용 -> 새 리비전 등록 -> 서비스 업데이트
mutate_td() {
  local svc="$1" filter="$2"
  aws ecs describe-task-definition --task-definition "$(svc_td "$svc")" --query taskDefinition \
    | jq "del(.taskDefinitionArn,.revision,.status,.requiresAttributes,.compatibilities,.registeredAt,.registeredBy,.deregisteredAt) | $filter" \
    > "$TMP/td.json"
  local arn
  arn=$(aws ecs register-task-definition --cli-input-json "file://$TMP/td.json" \
    --query taskDefinition.taskDefinitionArn --output text)
  aws ecs update-service --cluster "$CLUSTER" --service "$svc" --task-definition "$arn" >/dev/null
  echo "[$svc] -> $arn"
}

case "${1:-}" in
  1)
    echo "== Scenario 1: 새 버전 배포 =="
    mutate_td api '.containerDefinitions |= map(if .name=="api" then .image |= sub(":[^:]+$"; ":v1-hotfix") else . end)'
    ;;
  2)
    echo "== Scenario 2: 보안팀의 IAM 정리 작업 =="
    ROLE="$(terraform -chdir="$ROOT/infra/services" output -raw execution_role_name)"
    aws iam delete-role-policy --role-name "$ROLE" --policy-name read-inventory-secret
    aws ecs update-service --cluster "$CLUSTER" --service inventory --force-new-deployment >/dev/null
    echo "inventory 재배포 시작"
    ;;
  3)
    echo "== Scenario 3: 플랫폼팀의 헬스체크 표준화 작업 =="
    for tg in $(terraform -chdir="$ROOT/infra/services" output -json target_groups | jq -r '.[]'); do
      aws elbv2 modify-target-group --target-group-arn "$tg" --health-check-path /healthz >/dev/null
    done
    echo "target group 설정 변경 완료"
    ;;
  4)
    echo "== Scenario 4: 비용 최적화 - 컨테이너 메모리 하드 리밋 설정 =="
    mutate_td api '.containerDefinitions |= map(if .name=="api" then .memory = 256 else . end)'
    echo "배포 완료 후 다음 트래픽을 흘려보세요:"
    echo "  for i in \$(seq 1 30); do curl -s \"\$ALB/leak?mb=20\"; echo; done"
    ;;
  5)
    echo "== Scenario 5: 배치 팀의 대용량 작업 실행 =="
    cat > "$TMP/big.json" <<JSON
{
  "family": "${CLUSTER}-batch-big",
  "networkMode": "awsvpc",
  "requiresCompatibilities": ["EC2"],
  "cpu": "4096",
  "memory": "16384",
  "runtimePlatform": {"operatingSystemFamily": "LINUX", "cpuArchitecture": "${ARCH}"},
  "containerDefinitions": [{
    "name": "batch",
    "image": "public.ecr.aws/docker/library/busybox:stable",
    "essential": true,
    "command": ["sh", "-c", "echo crunching; sleep 600"]
  }]
}
JSON
    TD=$(aws ecs register-task-definition --cli-input-json "file://$TMP/big.json" \
      --query taskDefinition.taskDefinitionArn --output text)
    SUBNETS=$(terraform -chdir="$ROOT/infra/foundation" output -json private_subnet_ids | jq -r 'join(",")')
    SG=$(terraform -chdir="$ROOT/infra/services" output -raw api_security_group_id)
    aws ecs run-task --cluster "$CLUSTER" --task-definition "$TD" --count 2 \
      --capacity-provider-strategy "capacityProvider=$EC2_CP,weight=1" \
      --network-configuration "awsvpcConfiguration={subnets=[$SUBNETS],securityGroups=[$SG]}" \
      --started-by gameday-5 --query 'tasks[].taskArn' --output text
    ;;
  6)
    echo "== Scenario 6: worker 신규 버전 배포 =="
    mutate_td worker '.containerDefinitions |= map(if .name=="worker" then .environment |= map(if .name=="IGNORE_SIGTERM" then .value="true" else . end) else . end)'
    echo "배포가 끝나면:"
    echo "  1) curl -s -XPOST \"\$ALB/orders/bulk?count=300\""
    echo "  2) 20초 뒤 Spot 회수를 시뮬레이션합니다 (stop-task 는 task protection 과 무관하게 즉시 SIGTERM):"
    echo "     aws ecs stop-task --cluster \$CLUSTER --reason 'spot interruption drill' \\"
    echo "       --task \$(aws ecs list-tasks --cluster \$CLUSTER --service-name worker --query 'taskArns[0]' --output text)"
    echo "  3) worker 로그, 태스크 종료 정보, 큐(DLQ 포함)를 관찰하세요"
    ;;
  7)
    echo "== Scenario 7: 네트워크팀의 보안그룹 감사 =="
    SG=$(terraform -chdir="$ROOT/infra/services" output -raw inventory_security_group_id)
    RULES=$(aws ec2 describe-security-group-rules --filters "Name=group-id,Values=$SG" \
      --query 'SecurityGroupRules[?!IsEgress].SecurityGroupRuleId' --output text)
    # shellcheck disable=SC2086
    aws ec2 revoke-security-group-ingress --group-id "$SG" --security-group-rule-ids $RULES >/dev/null
    echo "감사 완료"
    ;;
  *)
    echo "usage: $0 <1-7>"; exit 1 ;;
esac
