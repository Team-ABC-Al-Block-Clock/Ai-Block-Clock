#!/usr/bin/env bash
#
# 배포 워크플로(.github/workflows/deploy.yml)가 실행한다. 배포 파일을 서버로 보내고 infra/deploy-remote.sh 를 부른다.
#
#   bash .github/scripts/deploy-over-ssh.sh <이미지 저장소 주소> <커밋 SHA>
#
# 환경 변수(GitHub Secrets)
#   EC2_HOST         서버 고정 IP
#   EC2_PRIVATE_KEY  SSH 비공개 키
#   EC2_KNOWN_HOSTS  서버 호스트 키 한 줄. 이 키가 아닌 서버에는 접속하지 않는다
#
# 비밀값은 보내지 않는다. 서버가 Parameter Store 에서 직접 읽는다.
set -euo pipefail

REGISTRY="${1:?이미지 저장소 주소가 필요하다}"
TAG="${2:?커밋 SHA가 필요하다}"
: "${EC2_HOST:?}" "${EC2_PRIVATE_KEY:?}" "${EC2_KNOWN_HOSTS:?}"

# 서버 명령 줄에 그대로 들어가므로 모양을 확인한다
if [[ ! "$REGISTRY" =~ ^[0-9]{12}\.dkr\.ecr\.ap-northeast-2\.amazonaws\.com$ || ! "$TAG" =~ ^[0-9a-f]{40}$ ]]; then
  echo "::error::이미지 저장소 주소나 커밋 SHA의 형식이 아니다"
  exit 1
fi

# 키는 러너의 임시 폴더에만 두고 끝나면 지운다
SSH_DIR="$(mktemp -d)"
trap 'rm -rf "$SSH_DIR"' EXIT
(
  umask 077
  printf '%s\n' "$EC2_PRIVATE_KEY" | tr -d '\r' > "$SSH_DIR/key"
  printf '%s\n' "$EC2_KNOWN_HOSTS" | tr -d '\r' > "$SSH_DIR/known_hosts"
)
server() {
  ssh -i "$SSH_DIR/key" -o BatchMode=yes -o IdentitiesOnly=yes -o StrictHostKeyChecking=yes \
    -o UserKnownHostsFile="$SSH_DIR/known_hosts" -o ConnectTimeout=20 -o ServerAliveInterval=30 \
    "ec2-user@$EC2_HOST" "$@"
}

# 배포마다 새 폴더에 둔다. 같은 커밋을 설정만 바꿔 다시 배포할 때도 앞 배포로 되돌릴 수 있다
RELEASE="/opt/aiblockclock/releases/$(date -u +%Y%m%dT%H%M%SZ)-$TAG"
echo "배포 파일을 보낸다: ${TAG:0:12}"
tar -czf - -C infra compose.yaml deploy-remote.sh backup.sh -C ../frontend --transform='s,^dist,web,' dist \
  | server "mkdir -p '$RELEASE' && tar -xzf - -C '$RELEASE'"

server "bash '$RELEASE/deploy-remote.sh' '$REGISTRY' '$TAG'"
