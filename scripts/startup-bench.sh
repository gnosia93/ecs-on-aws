#!/usr/bin/env bash
# Module 9: 이미지별 Fargate 태스크 기동 시간 측정
#   사용법: scripts/startup-bench.sh <image-uri> [count=5] [label]
#   예)     scripts/startup-bench.sh "$(terraform -chdir=infra/foundation output -json ecr_repository_urls | jq -r '."fat-api"'):v1" 5 fat
set -euo pipefail
IMAGE="${1:?usage: startup-bench.sh <image-uri> [count] [label]}"
COUNT="${2:-5}"
LABEL="${3:-bench}"

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/scripts/env.sh" >/dev/null
TMP="$(mktemp -d)"; trap 'rm -rf "$TMP"' EXIT

EXEC_ROLE="$(terraform -chdir="$ROOT/infra/services" output -raw execution_role_arn)"
SUBNETS="$(terraform -chdir="$ROOT/infra/foundation" output -json private_subnet_ids | jq -r 'join(",")')"
SG="$(terraform -chdir="$ROOT/infra/services" output -raw worker_security_group_id)"
LOG_GROUP="/ecs/${CLUSTER}/worker"

cat > "$TMP/td.json" <<JSON
{
  "family": "${CLUSTER}-bench-${LABEL}",
  "networkMode": "awsvpc",
  "requiresCompatibilities": ["FARGATE"],
  "cpu": "512",
  "memory": "1024",
  "executionRoleArn": "${EXEC_ROLE}",
  "runtimePlatform": {"operatingSystemFamily": "LINUX", "cpuArchitecture": "${ARCH}"},
  "containerDefinitions": [{
    "name": "app",
    "image": "${IMAGE}",
    "essential": true,
    "command": ["sh", "-c", "echo started; sleep 60"],
    "logConfiguration": {"logDriver": "awslogs", "options": {
      "awslogs-group": "${LOG_GROUP}", "awslogs-region": "${AWS_REGION}", "awslogs-stream-prefix": "bench-${LABEL}"}}
  }]
}
JSON
TD=$(aws ecs register-task-definition --cli-input-json "file://$TMP/td.json" --query taskDefinition.taskDefinitionArn --output text)
echo ">> $TD  image=$IMAGE  count=$COUNT"

ARNS=$(aws ecs run-task --cluster "$CLUSTER" --task-definition "$TD" --count "$COUNT" --launch-type FARGATE \
  --network-configuration "awsvpcConfiguration={subnets=[$SUBNETS],securityGroups=[$SG]}" \
  --started-by "bench-${LABEL}" --query 'tasks[].taskArn' --output text)

echo ">> waiting for RUNNING ..."
# shellcheck disable=SC2086
aws ecs wait tasks-running --cluster "$CLUSTER" --tasks $ARNS || echo "(일부 태스크가 RUNNING 에 도달하지 못함)"
# shellcheck disable=SC2086
aws ecs describe-tasks --cluster "$CLUSTER" --tasks $ARNS | python3 "$ROOT/scripts/task-timeline.py"

for a in $ARNS; do aws ecs stop-task --cluster "$CLUSTER" --task "$a" --reason "bench done" >/dev/null; done
echo ">> stopped bench tasks"
