# 서버 1대. nginx 뒤에서 컨테이너 다섯 개(백엔드 · AI 서버 · 추천 · MySQL · RabbitMQ)가 돈다.
# 접속과 배포 명령은 SSH(키 로그인)로 한다.

# Amazon Linux 2023 arm64의 최신 이미지(AWS 공개 SSM 파라미터).
# 서버를 만든 뒤에는 ami 변경을 무시하므로, 새 이미지가 나와도 서버가 몰래 바뀌지 않는다.
data "aws_ssm_parameter" "al2023_arm64" {
  name = "/aws/service/ami-amazon-linux-latest/al2023-ami-kernel-default-arm64"
}

# 서버에 넣는 SSH 공개 키. 비공개 키는 운영자 PC와 GitHub Secret에만 있다.
resource "aws_key_pair" "app" {
  key_name   = "aiblockclock-app"
  public_key = var.ssh_public_key
}

# 서버의 공인 IP. app.aiblockclock.kr 과 배포가 이 주소로 붙는다. 서버를 바꿔도 그대로 남는다.
resource "aws_eip" "app" {
  domain = "vpc"

  tags = {
    Name = "aiblockclock-app"
  }
}

# 데이터 디스크. DB·메시지·사용자 파일·결과물·추천 색인을 둔다(서버의 /data).
# 서버와 따로 두어 서버를 새로 만들어도 데이터가 남는다.
resource "aws_ebs_volume" "data" {
  availability_zone = aws_subnet.public.availability_zone
  type              = "gp3"
  size              = 10
  encrypted         = true

  tags = {
    Name = "aiblockclock-data"
  }

  lifecycle {
    prevent_destroy = true
  }
}

resource "aws_instance" "app" {
  ami                    = data.aws_ssm_parameter.al2023_arm64.insecure_value
  instance_type          = var.instance_type
  subnet_id              = aws_subnet.public.id
  vpc_security_group_ids = [aws_security_group.app.id]
  iam_instance_profile   = aws_iam_instance_profile.app_server.name
  key_name               = aws_key_pair.app.key_name

  # 첫 부팅 때 한 번 도는 준비 스크립트. 비밀값은 넣지 않는다(콘솔·메타데이터에서 보인다).
  # Windows에서 체크아웃하면 줄바꿈이 CRLF가 될 수 있다. bash는 \r 때문에 깨지므로 모두 지운다.
  # user data 한도가 16KB라 압축해서 넣는다(cloud-init이 풀어서 실행한다).
  user_data_base64 = base64gzip(replace(templatefile("${path.module}/server_user_data.sh.tftpl", {
    domain         = local.app_domain
    eip            = aws_eip.app.public_ip
    certbot_email  = local.certbot_email
    data_volume_id = replace(aws_ebs_volume.data.id, "-", "")
    nginx_conf     = file("${path.module}/../../nginx/aiblockclock.conf")
  }), "\r", ""))

  # 운영체제와 컨테이너 이미지만 둔다.
  root_block_device {
    volume_type           = "gp3"
    volume_size           = 20
    encrypted             = true
    delete_on_termination = true
  }

  # IMDSv2만, 한 단계까지만. 컨테이너는 Docker 네트워크를 한 번 더 지나므로 서버 역할의 자격 증명을 받지 못한다.
  # 이미지 받기·설정값 읽기·백업·로그는 모두 서버(호스트)가 한다.
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  # 하드웨어 장애 때 같은 인스턴스 ID·EIP로 복구된다.
  maintenance_options {
    auto_recovery = "default"
  }

  tags = {
    Name = "aiblockclock-app"
  }

  # AMI나 준비 스크립트를 바꿔도 plan이 서버를 몰래 갈아 끼우지 않게 한다.
  # 바꾼 것을 반영하려면 사람이 -replace 로 교체한다(terraform apply -replace=aws_instance.app).
  lifecycle {
    ignore_changes = [ami, user_data_base64]
  }
}

resource "aws_eip_association" "app" {
  instance_id   = aws_instance.app.id
  allocation_id = aws_eip.app.id
}

# 서버를 교체할 때는 서버를 먼저 멈춘 뒤 디스크를 뗀다. DB가 쓰는 중에 떨어지지 않게 한다.
resource "aws_volume_attachment" "data" {
  device_name                    = "/dev/sdf"
  volume_id                      = aws_ebs_volume.data.id
  instance_id                    = aws_instance.app.id
  stop_instance_before_detaching = true
}
