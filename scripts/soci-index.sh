#!/usr/bin/env bash
# Module 9: SOCI index 생성 (SOCI Index Manifest v2, `soci convert --standalone`)
#
#   containerd 없이 Linux 컨테이너 안에서 skopeo + soci 로 변환한다 -> Docker 만 있으면 된다.
#     1) skopeo copy  : 레지스트리 -> OCI archive
#     2) soci convert : OCI archive -> SOCI index 가 포함된 OCI archive
#     3) skopeo copy  : OCI archive -> 레지스트리 (<tag>-soci)
#
#   사용법: scripts/soci-index.sh <image-uri:tag> [dest-tag]
#   예)     scripts/soci-index.sh "${FAT_REPO}:v1"          # -> ${FAT_REPO}:v1-soci
#
#   환경변수
#     SOCI_VERSION     (기본 0.16.1)
#     SOCI_MIN_LAYER   SOCI zTOC 를 만들 최소 레이어 크기(byte). soci 기본값은 10MiB
#     TLS_VERIFY       false 면 레지스트리 TLS 검증 끔 (로컬 테스트용)
#
#   ⚠️ 이미지 전체를 내려받았다가 다시 올린다. 1GB 이미지라면 노트북 회선에서 수 분 걸린다.
#      빌드 파이프라인(CodeBuild 등)에서 실행하는 것이 실제 운영 형태다.
set -euo pipefail
SRC="${1:?usage: soci-index.sh <image-uri:tag> [dest-tag]}"
DST="${SRC%:*}:${2:-${SRC##*:}-soci}"
REGISTRY="${SRC%%/*}"

CREDS=""
if [[ "$REGISTRY" =~ \.dkr\.ecr\.([a-z0-9-]+)\.amazonaws\.com$ ]]; then
  CREDS="AWS:$(aws ecr get-login-password --region "${BASH_REMATCH[1]}")"
fi

echo ">> $SRC  ->  $DST"
docker run --rm \
  -e SRC="$SRC" -e DST="$DST" -e CREDS="$CREDS" \
  -e SOCI_VERSION="${SOCI_VERSION:-0.16.1}" -e SOCI_MIN_LAYER="${SOCI_MIN_LAYER:-}" \
  -e TLS_VERIFY="${TLS_VERIFY:-true}" -e DEBIAN_FRONTEND=noninteractive \
  ${DOCKER_NETWORK:+--network "$DOCKER_NETWORK"} \
  public.ecr.aws/docker/library/debian:stable-slim bash -euo pipefail -c '
    apt-get update -qq && apt-get install -y -qq --no-install-recommends skopeo curl ca-certificates >/dev/null
    case "$(uname -m)" in x86_64) A=amd64 ;; aarch64) A=arm64 ;; *) echo "unsupported arch"; exit 1 ;; esac
    curl -fsSL "https://github.com/awslabs/soci-snapshotter/releases/download/v${SOCI_VERSION}/soci-snapshotter-${SOCI_VERSION}-linux-${A}-static.tar.gz" \
      | tar -C /usr/local/bin -xz soci
    AUTH_SRC=(); AUTH_DST=()
    if [ -n "$CREDS" ]; then AUTH_SRC=(--src-creds "$CREDS"); AUTH_DST=(--dest-creds "$CREDS"); fi
    MIN=(); if [ -n "$SOCI_MIN_LAYER" ]; then MIN=(--min-layer-size "$SOCI_MIN_LAYER"); fi
    mkdir -p /work && cd /work

    echo ">> [1/3] pull (skopeo)"
    skopeo copy -q --all --src-tls-verify="$TLS_VERIFY" "${AUTH_SRC[@]}" "docker://$SRC" oci-archive:src.tar

    echo ">> [2/3] soci convert --standalone"
    soci convert --standalone --all-platforms "${MIN[@]}" src.tar dst.tar

    echo ">> [3/3] push (skopeo)"
    skopeo copy -q --all --dest-tls-verify="$TLS_VERIFY" "${AUTH_DST[@]}" oci-archive:dst.tar "docker://$DST"
    echo ">> done"
  '
echo "   비교: scripts/startup-bench.sh \"$DST\" 5 soci"
