# 서버(EC2)의 역할. 서버의 배포 스크립트·백업·Docker가 쓰고, 컨테이너 안에서는 쓸 수 없다(server.tf의 hop 제한 1).
# - ECR: 우리 저장소 3개에서만 이미지를 받는다.
# - SSM Parameter Store: /aiblockclock/main 아래 설정값만 읽는다. 복호화는 SSM을 거칠 때만.
# - S3: 백업 버킷에 올리고 읽는다. 지우는 권한은 없다.
# - CloudWatch Logs: 컨테이너 로그 그룹에 쓰기만 한다.
# Session Manager 권한은 두지 않는다. 접속은 SSH 키로 한다.

data "aws_iam_policy_document" "app_server_assume" {
  statement {
    actions = ["sts:AssumeRole"]

    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "app_server" {
  name               = "aiblockclock-app-server"
  description        = "AI Block Clock server - image pull, parameters, backup, logs"
  assume_role_policy = data.aws_iam_policy_document.app_server_assume.json
}

data "aws_iam_policy_document" "app_server" {
  statement {
    sid       = "EcrLogin"
    actions   = ["ecr:GetAuthorizationToken"]
    resources = ["*"]
  }

  statement {
    sid = "EcrPullImages"
    actions = [
      "ecr:BatchCheckLayerAvailability",
      "ecr:BatchGetImage",
      "ecr:GetDownloadUrlForLayer",
    ]
    resources = [for repository in aws_ecr_repository.app : repository.arn]
  }

  statement {
    sid = "ReadParameters"
    actions = [
      "ssm:GetParameter",
      "ssm:GetParameters",
      "ssm:GetParametersByPath",
    ]
    resources = [
      "arn:aws:ssm:${local.region}:${local.account_id}:parameter${local.ssm_parameter_path}",
      "arn:aws:ssm:${local.region}:${local.account_id}:parameter${local.ssm_parameter_path}/*",
    ]
  }

  statement {
    sid       = "DecryptParametersViaSsmOnly"
    actions   = ["kms:Decrypt"]
    resources = ["*"]

    condition {
      test     = "StringEquals"
      variable = "kms:ViaService"
      values   = ["ssm.${local.region}.amazonaws.com"]
    }
  }

  statement {
    sid       = "ListBackups"
    actions   = ["s3:ListBucket"]
    resources = [aws_s3_bucket.backup.arn]
  }

  statement {
    sid       = "WriteAndReadBackups"
    actions   = ["s3:PutObject", "s3:GetObject"]
    resources = ["${aws_s3_bucket.backup.arn}/*"]
  }

  statement {
    sid     = "WriteAppLogs"
    actions = ["logs:CreateLogStream", "logs:PutLogEvents"]
    resources = [
      aws_cloudwatch_log_group.app.arn,
      "${aws_cloudwatch_log_group.app.arn}:*",
    ]
  }
}

resource "aws_iam_role_policy" "app_server" {
  name   = "aiblockclock-app-server"
  role   = aws_iam_role.app_server.id
  policy = data.aws_iam_policy_document.app_server.json
}

resource "aws_iam_instance_profile" "app_server" {
  name = "aiblockclock-app-server"
  role = aws_iam_role.app_server.name
}
