#!/usr/bin/env bash
# GameDay 복구: Terraform 이 drift(태스크 정의 리비전, IAM 정책, TG 설정, SG 규칙)를 되돌린다.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
# shellcheck disable=SC1091
source "$ROOT/scripts/env.sh" >/dev/null

# Scenario 5 정리
for t in $(aws ecs list-tasks --cluster "$CLUSTER" --started-by gameday-5 --query 'taskArns' --output text); do
  aws ecs stop-task --cluster "$CLUSTER" --task "$t" --reason "gameday reset" >/dev/null && echo "stopped $t"
done

terraform -chdir="$ROOT/infra/services" apply -auto-approve

# 시크릿 권한 복구 후 inventory 를 다시 띄운다 (Scenario 2)
aws ecs update-service --cluster "$CLUSTER" --service inventory --force-new-deployment >/dev/null
echo "reset done"
