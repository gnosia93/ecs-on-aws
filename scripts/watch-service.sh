#!/usr/bin/env bash
# 사용법: scripts/watch-service.sh <service> [interval]
# 서비스의 deployment/태스크 상태와 최근 이벤트를 주기적으로 보여준다.
set -uo pipefail
SVC="${1:?usage: watch-service.sh <service>}"
INTERVAL="${2:-5}"
: "${CLUSTER:?source scripts/env.sh 먼저 실행}"

while true; do
  clear
  date
  aws ecs describe-services --cluster "$CLUSTER" --services "$SVC" --output json \
    | jq -r '.services[0] |
      "service=\(.serviceName) desired=\(.desiredCount) running=\(.runningCount) pending=\(.pendingCount)",
      "--- deployments",
      (.deployments[] | "  \(.status) \(.rolloutState // "-") td=\(.taskDefinition|split("/")[1]) desired=\(.desiredCount) running=\(.runningCount) failed=\(.failedTasks)"),
      "--- events (latest 6)",
      (.events[:6][] | "  \(.createdAt|tostring|.[11:19]) \(.message)")'
  echo "--- tasks"
  ARNS=$(aws ecs list-tasks --cluster "$CLUSTER" --service-name "$SVC" --query 'taskArns' --output text)
  if [ -n "$ARNS" ] && [ "$ARNS" != "None" ]; then
    # shellcheck disable=SC2086
    aws ecs describe-tasks --cluster "$CLUSTER" --tasks $ARNS --output json \
      | jq -r '.tasks[] | "  \(.taskArn|split("/")[-1][:12]) \(.lastStatus)/\(.desiredStatus) health=\(.healthStatus) cp=\(.capacityProviderName // "-") az=\(.availabilityZone) td=\(.taskDefinitionArn|split("/")[1]) stop=\(.stoppedReason // "")"'
  fi
  sleep "$INTERVAL"
done
