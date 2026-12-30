output "server_ip" {
  description = "서버의 고정 IP. GitHub Secret EC2_HOST"
  value       = aws_eip.app.public_ip
}

output "github_deploy_role_arn" {
  description = "배포 워크플로가 쓰는 역할. GitHub Secret AWS_DEPLOY_ROLE_ARN"
  value       = aws_iam_role.github_deploy.arn
}

output "backup_bucket" {
  description = "백업 버킷 이름"
  value       = aws_s3_bucket.backup.bucket
}
