# 컨테이너 로그. compose 의 awslogs 드라이버가 서버 역할로 여기에 보낸다.
# 서버에서 docker logs 로도 계속 볼 수 있다. 알람은 아직 두지 않는다.
resource "aws_cloudwatch_log_group" "app" {
  name              = local.app_log_group_name
  retention_in_days = 14
}
