# 이 구성의 상태도 자기가 만든 버킷에 둔다.
# 처음 만들 때는 버킷이 없으므로 이 파일을 잠시 다른 이름으로 바꿔 로컬 상태로 적용하고,
# 버킷이 생기면 이름을 되돌린 뒤
#   terraform init -migrate-state -backend-config=../backend.hcl
# 로 상태를 버킷으로 옮긴다. 순서는 infra/README.md.
terraform {
  backend "s3" {
    key          = "bootstrap/terraform.tfstate"
    region       = "ap-northeast-2"
    encrypt      = true
    use_lockfile = true
  }
}
