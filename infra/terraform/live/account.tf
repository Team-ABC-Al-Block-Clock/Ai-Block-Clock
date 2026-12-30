# 계정(서울 리전) 단위 기본값.

# 새로 만드는 EBS 볼륨을 모두 암호화한다(기본 키 aws/ebs).
resource "aws_ebs_encryption_by_default" "this" {
  enabled = true
}

# 밖에 공개하는 S3 버킷은 없다. 실수로 공개하는 것도 막는다.
resource "aws_s3_account_public_access_block" "this" {
  block_public_acls       = true
  ignore_public_acls      = true
  block_public_policy     = true
  restrict_public_buckets = true
}
