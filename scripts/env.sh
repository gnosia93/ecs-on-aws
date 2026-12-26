#!/usr/bin/env bash
# 사용법: source scripts/env.sh
# Terraform output 을 셸 환경변수로 export 한다.

WS_ROOT="$(cd "$(dirname "${BASH_SOURCE[0]:-$0}")/.." && pwd)"
export WS_ROOT

_tf() { terraform -chdir="$WS_ROOT/infra/$1" output -raw "$2" 2>/dev/null; }

export AWS_REGION="$(_tf foundation region)"
export AWS_DEFAULT_REGION="$AWS_REGION"
export CLUSTER="$(_tf foundation cluster_name)"
export ARCH="$(_tf foundation cpu_architecture)"
export ASG="$(_tf foundation ec2_asg_name)"
export EC2_CP="$(_tf foundation ec2_capacity_provider)"
export ALB="http://$(_tf foundation alb_dns_name)"
export ALB_TEST="${ALB}:8080"
export QUEUE_URL="$(_tf services orders_queue_url)"
export DLQ_URL="$(_tf services orders_dlq_url)"

echo "WS_ROOT   = $WS_ROOT"
echo "AWS_REGION= $AWS_REGION"
echo "CLUSTER   = $CLUSTER  (arch: $ARCH)"
echo "ALB       = $ALB"
echo "QUEUE_URL = ${QUEUE_URL:-<services 스택 배포 전>}"
