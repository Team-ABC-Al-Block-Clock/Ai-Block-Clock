# 설정값 중 Terraform이 만드는 것. 모두 /aiblockclock/main/<환경 변수 이름> 이다.
# 비밀번호와 토큰은 적용할 때 AWS가 난수를 만들고 SSM에 write-only로만 넣는다(상태에 남지 않고, 사람도 보지 않는다).
#
# 사람이 가진 값(LLM_API_KEY 등)은 Terraform이 관리하지 않는다. 넣는 방법은 infra/README.md.

locals {
  # 바꿀 때 그 값만 1씩 올린다.
  # MYSQL_* 와 RABBITMQ_PASSWORD 는 처음 켤 때만 컨테이너에 적용된다. 올리기 전에 서버 안의 비밀번호부터 바꿔야 한다.
  generated_secret_versions = {
    MYSQL_PASSWORD      = 1
    MYSQL_ROOT_PASSWORD = 1
    RABBITMQ_PASSWORD   = 1
    SERVICE_TOKEN       = 1 # 백엔드 ↔ AI 서버 · 추천 서비스 사이의 인증
  }
}

ephemeral "aws_secretsmanager_random_password" "generated" {
  for_each = local.generated_secret_versions

  password_length     = 48
  exclude_punctuation = true
  include_space       = false
}

resource "aws_ssm_parameter" "generated" {
  for_each = local.generated_secret_versions

  name             = "${local.ssm_parameter_path}/${each.key}"
  description      = "AI Block Clock ${each.key} (generated, write-only)"
  type             = "SecureString"
  value_wo         = ephemeral.aws_secretsmanager_random_password.generated[each.key].random_password
  value_wo_version = each.value
}

resource "aws_ssm_parameter" "backup_bucket" {
  name        = "${local.ssm_parameter_path}/BACKUP_BUCKET"
  description = "AI Block Clock backup bucket name"
  type        = "String"
  value       = aws_s3_bucket.backup.bucket
}
