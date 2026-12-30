# 계정 번호는 레포에 적지 않고 로그인한 계정에서 읽는다.
data "aws_caller_identity" "current" {}

locals {
  account_id = data.aws_caller_identity.current.account_id
  region     = "ap-northeast-2"

  root_domain   = "aiblockclock.kr"
  app_domain    = "app.aiblockclock.kr"
  certbot_email = "support@aiblockclock.kr"

  # 이미지 저장소. 배포 워크플로가 이 이름으로 올린다.
  image_names = toset(["backend", "ai-runtime", "recommend"])

  # 설정값은 이 경로 아래에 환경 변수 이름 그대로 둔다(/aiblockclock/main/MYSQL_PASSWORD 등).
  # 배포 스크립트가 이 경로를 읽어 서버의 .env를 만든다.
  ssm_parameter_path = "/aiblockclock/main"

  app_log_group_name = "/aiblockclock/app"

  # 이 저장소는 OIDC 토큰의 sub를 불변 형식으로 발급한다: repo:<소유자>@<소유자 ID>/<저장소>@<저장소 ID>:ref:...
  # 확인: gh api repos/Team-ABC-Al-Block-Clock/Ai-Block-Clock/actions/oidc/customization/sub
  github_oidc_subject_prefix = "repo:Team-ABC-Al-Block-Clock@336315715/Ai-Block-Clock@1469684732"
}
