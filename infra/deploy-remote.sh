#!/usr/bin/env bash
#
# 서버에서 도는 배포 스크립트. 배포 워크플로가 SSH로 부른다(.github/scripts/deploy-over-ssh.sh).
#
#   bash /opt/aiblockclock/releases/<시각>-<커밋 SHA>/deploy-remote.sh <이미지 저장소 주소> <커밋 SHA>
#
# 이 스크립트, compose.yaml, backup.sh, 화면 파일(web/)은 배포할 커밋의 것이 같은 폴더에 함께 온다.
#
# 순서
#   1. Parameter Store 값으로 설정 파일(.env)을 만들고, 빠진 값이 있으면 멈춘다.
#   2. 이미지를 받고, 돌고 있는 DB를 백업한다.
#   3. 컨테이너를 바꾸고 다섯 개가 모두 정상이 될 때까지 기다린다.
#   4. 정상이면 화면 파일을 바꾸고 current 를 이 폴더로 옮긴다. 아니면 current(마지막 성공)로 되돌리고 실패로 끝낸다.
#
# 출력은 공개된 Actions 로그에 실린다. 비밀값과 앱 로그는 찍지 않는다.
set -euo pipefail

REGISTRY="${1:?이미지 저장소 주소가 필요하다}"
TAG="${2:?커밋 SHA가 필요하다}"
APP_DIR="${ABC_APP_DIR:-/opt/aiblockclock}"
WEB_DIR="${ABC_WEB_DIR:-/var/www/aiblockclock}"
HEALTH_TIMEOUT="${ABC_HEALTH_TIMEOUT:-300}"
REGION="ap-northeast-2"
PARAM_PATH="/aiblockclock/main"

RELEASE="$(cd "$(dirname "$0")" && pwd -P)"
CURRENT="$(readlink -f "$APP_DIR/current" 2> /dev/null || true)"
[[ -f "$CURRENT/compose.yaml" ]] || CURRENT=""

log() { echo "[deploy] $*"; }
record() { echo "$(date -u +%FT%TZ) $TAG $1" >> "$APP_DIR/deploy-history.log"; }

fail() {
  log "실패: $1"
  record "failed"
  exit 1
}

# compose_in <배포 폴더> <compose 명령...>
# 같은 폴더의 설정 파일(.env)은 compose 가 스스로 읽는다.
compose_in() {
  docker compose --project-directory "$1" -f "$1/compose.yaml" "${@:2}"
}

up() {
  compose_in "$1" up -d --remove-orphans --wait --wait-timeout "$HEALTH_TIMEOUT" > "$APP_DIR/last-up.log" 2>&1
}

# 이름='값' 꼴로 찍는다. 작은따옴표로 감싸야 값 안의 $ 를 compose 가 변수로 풀지 않는다
print_settings() {
  local name value
  echo "REGISTRY='$REGISTRY'"
  echo "IMAGE_TAG='$TAG'"
  aws ssm get-parameters-by-path --region "$REGION" --path "$PARAM_PATH" --with-decryption \
    --query 'Parameters[].[Name,Value]' --output text \
    | while IFS=$'\t' read -r name value; do
        name="${name##*/}"
        if [[ ! "$name" =~ ^[A-Z][A-Z0-9_]*$ || "$value" == *"'"* ]]; then
          log "쓸 수 없는 이름이거나 값에 작은따옴표가 있다: $name" >&2
          return 1
        fi
        echo "$name='$value'"
      done
}

# 지금 것과 새 것만 남긴다. 더 오래된 것으로 되돌릴 때는 저장소에서 다시 받는다
prune() {
  local ref dir current_tag
  current_tag="${CURRENT##*-}"
  docker images --format '{{.Repository}}:{{.Tag}}' | { grep "^$REGISTRY/aiblockclock/" || true; } | while read -r ref; do
    if [[ "${ref##*:}" != "$TAG" && "${ref##*:}" != "$current_tag" ]]; then
      docker rmi "$ref" > /dev/null 2>&1 || true
    fi
  done
  docker image prune -f > /dev/null 2>&1 || true
  for dir in "$APP_DIR"/releases/*/; do
    dir="${dir%/}"
    if [[ "$dir" != "$RELEASE" && "$dir" != "$CURRENT" ]]; then
      rm -rf "$dir"
    fi
  done
}

# 새 파일을 먼저 더하고 index.html 을 마지막에 바꾼다. 화면을 열어 둔 사람이 쓰던 옛 파일은 30일 뒤에 지운다
publish_web() {
  mkdir -p "$WEB_DIR"
  (cd "$RELEASE/web" && tar -cf - --exclude=./index.html .) | tar -xmf - -C "$WEB_DIR"
  cp "$RELEASE/web/index.html" "$WEB_DIR/index.html.new"
  mv -f "$WEB_DIR/index.html.new" "$WEB_DIR/index.html"
  find "$WEB_DIR/assets" -type f -mtime +30 -delete 2> /dev/null || true
}

log "시작: ${TAG:0:12}"
[[ -f "$RELEASE/web/index.html" ]] || fail "화면 파일이 없다"
(umask 077 && print_settings > "$RELEASE/.env") || fail "설정값을 읽지 못했다"
compose_in "$RELEASE" config -q || fail "빠진 설정값이 있다. 돌고 있는 서비스는 그대로다"

prune
aws ecr get-login-password --region "$REGION" | docker login --username AWS --password-stdin "$REGISTRY" > /dev/null 2>&1 \
  || fail "이미지 저장소에 로그인하지 못했다. 돌고 있는 서비스는 그대로다"
compose_in "$RELEASE" pull -q --policy missing > "$APP_DIR/last-pull.log" 2>&1 || fail "이미지를 받지 못했다. 돌고 있는 서비스는 그대로다"
if [[ "$(docker inspect -f '{{.State.Running}}' aiblockclock-mysql-1 2> /dev/null)" == "true" ]]; then
  bash "$RELEASE/backup.sh" || fail "배포 전 백업을 하지 못했다. 돌고 있는 서비스는 그대로다"
fi

if up "$RELEASE"; then
  publish_web
  ln -sfn "$RELEASE" "$APP_DIR/current"
  record "success"
  log "완료: 다섯 컨테이너가 모두 정상이다"
  exit 0
fi

log "정상이 되지 않은 컨테이너:"
compose_in "$RELEASE" ps -a --format '{{.Service}} {{.State}} {{.Health}}' \
  | { grep -v ' running healthy$' || true; } | sed 's/^/[deploy]   /'
log "로그는 CloudWatch 의 /aiblockclock/app 에서 본다"
if [[ -z "$CURRENT" ]]; then
  fail "되돌릴 배포가 없다"
fi
if up "$CURRENT"; then
  tag="${CURRENT##*-}"
  fail "앞 버전으로 되돌렸다: ${tag:0:12}"
fi
fail "앞 버전도 정상이 되지 않았다. 서버에서 직접 확인해야 한다"
