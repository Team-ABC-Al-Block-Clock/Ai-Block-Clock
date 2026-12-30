# 값은 live/terraform.tfvars 에 둔다 (gitignore). 틀은 terraform.tfvars.example.

variable "ssh_public_key" {
  description = "서버 접속·배포에 쓰는 SSH 공개 키 한 줄(ssh-ed25519 ...). 비공개 키는 레포·상태에 두지 않는다"
  type        = string

  validation {
    condition     = can(regex("^ssh-ed25519 [A-Za-z0-9+/=]+", var.ssh_public_key))
    error_message = "ssh-ed25519 공개 키 한 줄을 넣어야 한다(.pub 파일 내용)."
  }
}

variable "ssh_allowed_cidrs" {
  description = "22번 포트를 열어 줄 주소 범위. GitHub Actions 접속 IP가 계속 바뀌어 기본은 전체이고, 로그인은 키로만 된다"
  type        = list(string)
  default     = ["0.0.0.0/0"]
}

variable "instance_type" {
  description = "서버 크기(arm64). 4GB로 시작하고 메모리가 모자라면 t4g.large(8GB)로 올린다. 바꾸면 서버가 잠깐 멈췄다 켜진다"
  type        = string
  default     = "t4g.medium"

  validation {
    condition     = startswith(var.instance_type, "t4g.")
    error_message = "이미지를 arm64로 만들므로 t4g 계열만 쓴다."
  }
}

variable "budget_limit_usd" {
  description = "월 예산(USD). 크레딧을 빼기 전 사용액 기준"
  type        = number
  default     = 50
}

variable "budget_emails" {
  description = "예산 알림을 받을 이메일 주소"
  type        = list(string)

  validation {
    condition     = length(var.budget_emails) > 0
    error_message = "예산 알림을 받을 이메일을 하나 이상 넣어야 한다."
  }
}
