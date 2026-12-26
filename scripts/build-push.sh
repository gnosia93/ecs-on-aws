#!/usr/bin/env bash
# 사용법: scripts/build-push.sh <tag> [api inventory worker log-router]
set -euo pipefail

TAG="${1:?usage: build-push.sh <tag> [component...]}"
shift
if [ $# -gt 0 ]; then COMPONENTS=("$@"); else COMPONENTS=(api inventory worker log-router); fi

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
TF="terraform -chdir=$ROOT/infra/foundation output"
REGION="$($TF -raw region)"
ACCOUNT="$($TF -raw account_id)"
ARCH="$($TF -raw cpu_architecture)"
case "$ARCH" in
  ARM64) PLATFORM=linux/arm64 ;;
  *)     PLATFORM=linux/amd64 ;;
esac
REGISTRY="${ACCOUNT}.dkr.ecr.${REGION}.amazonaws.com"

aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY" >/dev/null

for c in "${COMPONENTS[@]}"; do
  REPO="$($TF -json ecr_repository_urls | jq -r --arg c "$c" '.[$c]')"
  echo ">> building $c ($PLATFORM) -> $REPO:$TAG"
  docker buildx build \
    --platform "$PLATFORM" \
    --provenance=false \
    -t "$REPO:$TAG" \
    --push \
    "$ROOT/app/$c"
  DIGEST="$(aws ecr describe-images --repository-name "${REPO#*/}" --image-ids imageTag="$TAG" \
    --query 'imageDetails[0].imageDigest' --output text --region "$REGION")"
  echo "   pushed $c:$TAG  digest=$DIGEST"
done
