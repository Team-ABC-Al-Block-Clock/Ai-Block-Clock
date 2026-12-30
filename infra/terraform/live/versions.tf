terraform {
  # 비밀번호를 상태에 남기지 않는 write-only 인자(value_wo)가 1.11부터다.
  required_version = ">= 1.11"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = "~> 6.0"
    }
  }
}
