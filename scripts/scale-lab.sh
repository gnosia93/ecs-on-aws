#!/usr/bin/env bash
# Module 11: 규모와 한계 실험
#
#   scripts/scale-lab.sh ip-up [desired=20]   # /28 서브넷에 서비스를 띄워 IP 고갈 재현
#   scripts/scale-lab.sh ip-down
#   scripts/scale-lab.sh throttle [calls=400] [parallel=40]   # ECS API throttling 관찰
#   scripts/scale-lab.sh burst-up <count> [maxPercent=200]    # 대량 태스크 기동 속도 측정
#   scripts/scale-lab.sh burst-redeploy [maxPercent]          # 대량 롤링 배포 시간 측정
#   scripts/scale-lab.sh burst-down
#
# ⚠️ throttle 은 계정+리전 단위 API 한도를 소모한다. 다른 워크로드가 없는 워크샵 계정에서만 실행할 것.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/scripts/env.sh" >/dev/null
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

FOUT() { terraform -chdir="$ROOT/infra/foundation" output "$@"; }
SOUT() { terraform -chdir="$ROOT/infra/services" output "$@"; }

IP_LAB_CIDR="${IP_LAB_CIDR:-10.20.240.0/28}"   # foundation 기본 VPC CIDR 의 미사용 대역
IP_LAB_TAG="${CLUSTER}-ip-lab"

# pull-through cache 경유 busybox (NAT 없이 VPC endpoint 로도 pull 가능)
BUSYBOX="$(FOUT -raw ecr_registry)/ecr-public/docker/library/busybox:stable"

register_td() {
  local family="$1"
  cat > "$TMP/td.json" <<JSON
{
  "family": "${family}",
  "networkMode": "awsvpc",
  "requiresCompatibilities": ["FARGATE"],
  "cpu": "256",
  "memory": "512",
  "executionRoleArn": "$(SOUT -raw execution_role_arn)",
  "runtimePlatform": {"operatingSystemFamily": "LINUX", "cpuArchitecture": "${ARCH}"},
  "containerDefinitions": [{
    "name": "app",
    "image": "${BUSYBOX}",
    "essential": true,
    "command": ["sh", "-c", "echo up; sleep 86400"],
    "stopTimeout": 2
  }]
}
JSON
  aws ecs register-task-definition --cli-input-json "file://$TMP/td.json" \
    --query taskDefinition.taskDefinitionArn --output text
}

wait_running() {
  local svc="$1" want="$2" start="$3"
  while true; do
    read -r running pending < <(aws ecs describe-services --cluster "$CLUSTER" --services "$svc" \
      --query 'services[0].[runningCount,pendingCount]' --output text)
    printf '\r  t=+%4ss running=%-4s pending=%-4s' "$(( $(date +%s) - start ))" "$running" "$pending"
    [ "$running" -ge "$want" ] && break
    sleep 5
  done
  echo
}

case "${1:-}" in
  ip-up)
    DESIRED="${2:-20}"
    AZ=$(aws ec2 describe-subnets --subnet-ids "$(FOUT -json private_subnet_ids | jq -r '.[0]')" \
      --query 'Subnets[0].AvailabilityZone' --output text)
    SUBNET=$(aws ec2 create-subnet --vpc-id "$(FOUT -raw vpc_id)" --cidr-block "$IP_LAB_CIDR" \
      --availability-zone "$AZ" \
      --tag-specifications "ResourceType=subnet,Tags=[{Key=Name,Value=$IP_LAB_TAG},{Key=Project,Value=$CLUSTER}]" \
      --query Subnet.SubnetId --output text)
    aws ec2 associate-route-table --subnet-id "$SUBNET" --route-table-id "$(FOUT -raw private_route_table_id)" >/dev/null
    echo "subnet $SUBNET ($IP_LAB_CIDR, $AZ) available IPs: $(aws ec2 describe-subnets --subnet-ids "$SUBNET" --query 'Subnets[0].AvailableIpAddressCount' --output text)"
    TD=$(register_td "$IP_LAB_TAG")
    aws ecs create-service --cluster "$CLUSTER" --service-name ip-lab --task-definition "$TD" \
      --desired-count "$DESIRED" --capacity-provider-strategy capacityProvider=FARGATE,weight=1 \
      --network-configuration "awsvpcConfiguration={subnets=[$SUBNET],securityGroups=[$(SOUT -raw worker_security_group_id)]}" \
      --query 'service.serviceName' --output text
    echo "관찰: scripts/watch-service.sh ip-lab"
    ;;
  ip-down)
    aws ecs delete-service --cluster "$CLUSTER" --service ip-lab --force >/dev/null 2>&1 || true
    echo "ip-lab 서비스 삭제 대기 (ENI 정리 포함, 수 분 소요)"
    aws ecs wait services-inactive --cluster "$CLUSTER" --services ip-lab || true
    SUBNET=$(aws ec2 describe-subnets --filters "Name=tag:Name,Values=$IP_LAB_TAG" --query 'Subnets[0].SubnetId' --output text)
    if [ "$SUBNET" != "None" ]; then
      for i in $(seq 1 30); do
        aws ec2 delete-subnet --subnet-id "$SUBNET" 2>/dev/null && { echo "deleted $SUBNET"; break; }
        echo "  ENI 가 아직 남아 있음, 재시도 ($i)"; sleep 10
      done
    fi
    ;;
  throttle)
    CALLS="${2:-400}"; PAR="${3:-40}"
    echo ">> describe-services x${CALLS}, parallel=${PAR}, AWS_MAX_ATTEMPTS=1 (SDK 재시도 끔)"
    START=$(date +%s)
    seq 1 "$CALLS" | AWS_MAX_ATTEMPTS=1 xargs -P "$PAR" -I{} sh -c \
      "aws ecs describe-services --cluster $CLUSTER --services api >/dev/null 2>>$TMP/err.log && echo ok || echo fail" \
      > "$TMP/result.log"
    echo "  elapsed: $(( $(date +%s) - START ))s  ok=$(grep -c ok "$TMP/result.log" || true)  fail=$(grep -c fail "$TMP/result.log" || true)"
    echo "  error types:"; grep -o -E '\(([A-Za-z]+)\)' "$TMP/err.log" | sort | uniq -c || echo "  (none)"
    echo
    echo ">> 같은 부하를 adaptive retry 로 (AWS_RETRY_MODE=adaptive, AWS_MAX_ATTEMPTS=10)"
    START=$(date +%s); : > "$TMP/err.log"
    seq 1 "$CALLS" | AWS_RETRY_MODE=adaptive AWS_MAX_ATTEMPTS=10 xargs -P "$PAR" -I{} sh -c \
      "aws ecs describe-services --cluster $CLUSTER --services api >/dev/null 2>>$TMP/err.log && echo ok || echo fail" \
      > "$TMP/result.log"
    echo "  elapsed: $(( $(date +%s) - START ))s  ok=$(grep -c ok "$TMP/result.log" || true)  fail=$(grep -c fail "$TMP/result.log" || true)"
    ;;
  burst-up)
    COUNT="${2:?count}"; MAXP="${3:-200}"
    TD=$(register_td "${CLUSTER}-burst")
    START=$(date +%s)
    aws ecs create-service --cluster "$CLUSTER" --service-name burst-lab --task-definition "$TD" \
      --desired-count "$COUNT" --capacity-provider-strategy capacityProvider=FARGATE,weight=1 \
      --deployment-configuration "maximumPercent=${MAXP},minimumHealthyPercent=100" \
      --network-configuration "awsvpcConfiguration={subnets=[$(FOUT -json private_subnet_ids | jq -r 'join(",")')],securityGroups=[$(SOUT -raw worker_security_group_id)]}" \
      >/dev/null
    echo ">> burst-lab: 0 -> $COUNT tasks"
    wait_running burst-lab "$COUNT" "$START"
    echo "  ${COUNT} tasks RUNNING in $(( $(date +%s) - START ))s"
    ;;
  burst-redeploy)
    MAXP="${2:-200}"
    COUNT=$(aws ecs describe-services --cluster "$CLUSTER" --services burst-lab --query 'services[0].desiredCount' --output text)
    START=$(date +%s)
    aws ecs update-service --cluster "$CLUSTER" --service burst-lab --force-new-deployment \
      --deployment-configuration "maximumPercent=${MAXP},minimumHealthyPercent=100" >/dev/null
    echo ">> rolling redeploy of $COUNT tasks with maximumPercent=$MAXP"
    aws ecs wait services-stable --cluster "$CLUSTER" --services burst-lab || true
    echo "  deployment stable in $(( $(date +%s) - START ))s"
    ;;
  burst-down)
    aws ecs delete-service --cluster "$CLUSTER" --service burst-lab --force >/dev/null && echo "burst-lab deleting"
    ;;
  *)
    sed -n '2,13p' "$0"; exit 1 ;;
esac
