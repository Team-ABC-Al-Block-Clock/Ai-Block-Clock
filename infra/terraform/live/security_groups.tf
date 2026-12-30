# 보안 그룹 설명(description)은 AWS가 영문·일부 기호만 받는다.

# 80·443·22만 연다. 백엔드·AI 서버·추천·MySQL·RabbitMQ 포트는 열지 않는다. 밖에서 오는 요청은 nginx만 받는다.
# 22는 배포(GitHub Actions)와 관리 접속용이다. Actions 접속 IP가 계속 바뀌어 범위를 좁히지 않고,
# 비밀번호 로그인은 막혀 있어 키로만 들어온다.
resource "aws_security_group" "app" {
  name        = "aiblockclock-app"
  description = "AI Block Clock server - HTTP, HTTPS and key-only SSH"
  vpc_id      = aws_vpc.main.id

  tags = {
    Name = "aiblockclock-app"
  }
}

resource "aws_vpc_security_group_ingress_rule" "http" {
  security_group_id = aws_security_group.app.id
  description       = "HTTP for certbot challenge and HTTPS redirect"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 80
  to_port           = 80
}

resource "aws_vpc_security_group_ingress_rule" "https" {
  security_group_id = aws_security_group.app.id
  description       = "HTTPS"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "tcp"
  from_port         = 443
  to_port           = 443
}

resource "aws_vpc_security_group_ingress_rule" "ssh" {
  for_each = toset(var.ssh_allowed_cidrs)

  security_group_id = aws_security_group.app.id
  description       = "SSH with key only - deploy and admin"
  cidr_ipv4         = each.value
  ip_protocol       = "tcp"
  from_port         = 22
  to_port           = 22
}

# 나가는 쪽은 열어 둔다: Gemini API, ECR, S3, 패키지 저장소.
resource "aws_vpc_security_group_egress_rule" "all" {
  security_group_id = aws_security_group.app.id
  description       = "Outbound to external APIs and AWS services"
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}
