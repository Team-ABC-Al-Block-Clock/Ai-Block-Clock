# 전용 VPC. 기본 VPC는 쓰지 않고 그대로 둔다.
# DB와 메시지 브로커가 서버 안에 있어 서브넷은 하나면 된다. NAT는 두지 않는다.

resource "aws_vpc" "main" {
  cidr_block           = "10.30.0.0/16"
  enable_dns_support   = true
  enable_dns_hostnames = true

  tags = {
    Name = "aiblockclock"
  }
}

resource "aws_internet_gateway" "main" {
  vpc_id = aws_vpc.main.id

  tags = {
    Name = "aiblockclock"
  }
}

resource "aws_subnet" "public" {
  vpc_id            = aws_vpc.main.id
  availability_zone = "ap-northeast-2a"
  cidr_block        = "10.30.0.0/24"

  # 서버가 EIP를 붙이기 전, 부팅 직후 패키지를 받으려면 공인 IP가 필요하다.
  # EIP를 붙이면 자동으로 받은 공인 IP는 반납된다.
  map_public_ip_on_launch = true

  tags = {
    Name = "aiblockclock-public"
  }
}

resource "aws_route_table" "public" {
  vpc_id = aws_vpc.main.id

  route {
    cidr_block = "0.0.0.0/0"
    gateway_id = aws_internet_gateway.main.id
  }

  tags = {
    Name = "aiblockclock-public"
  }
}

resource "aws_route_table_association" "public" {
  subnet_id      = aws_subnet.public.id
  route_table_id = aws_route_table.public.id
}

# VPC를 만들면 AWS가 같은 그룹끼리 모두 허용하는 기본 보안 그룹을 만든다.
# 아무것도 이 그룹을 쓰지 않도록 규칙을 모두 비운다.
resource "aws_default_security_group" "main" {
  vpc_id = aws_vpc.main.id

  tags = {
    Name = "aiblockclock-default-unused"
  }
}
