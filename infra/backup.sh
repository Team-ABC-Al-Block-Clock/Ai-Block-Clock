#!/usr/bin/env bash
#
# DB를 S3에 백업한다. 매일 새벽 4시(aiblockclock-backup.timer)와 배포 직전에 돈다.
# 되살리는 방법은 infra/README.md. 백업은 30일 뒤 S3가 지운다(infra/terraform/live/storage.tf).
set -euo pipefail

REGION="ap-northeast-2"
CONTAINER="aiblockclock-mysql-1"
BUCKET="$(aws ssm get-parameter --region "$REGION" --name /aiblockclock/main/BACKUP_BUCKET --query Parameter.Value --output text)"

FILE="$(mktemp)"
trap 'rm -f "$FILE"' EXIT

# 비밀번호는 컨테이너 안의 환경 변수를 쓴다. 명령 줄에 드러나지 않는다
docker exec "$CONTAINER" sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" exec mysqldump -uroot \
  --single-transaction --routines --triggers --no-tablespaces --databases "$MYSQL_DATABASE"' | gzip > "$FILE"

# 끝까지 쓰였을 때만 올린다
LAST_LINE="$(gunzip -c "$FILE" | tail -n 1)"
[[ "$LAST_LINE" == "-- Dump completed"* ]] || { echo "[backup] 백업 파일이 끝까지 쓰이지 않았다"; exit 1; }

KEY="mysql/$(date -u +%Y-%m-%dT%H%M%SZ).sql.gz"
aws s3 cp --region "$REGION" --only-show-errors "$FILE" "s3://$BUCKET/$KEY"
echo "[backup] 완료: $KEY ($(du -h "$FILE" | cut -f1))"
