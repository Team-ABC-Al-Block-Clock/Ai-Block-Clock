# AI Block Clock 인프라

리전은 모두 서울(`ap-northeast-2`)이다. 서버와 네트워크는 Terraform으로 만든다.

```
app.aiblockclock.kr → 고정 IP → 서버 t4g.medium (arm64, Amazon Linux 2023)
                                 ├─ nginx: 화면 파일, /api → 백엔드
                                 ├─ 컨테이너 5개: 백엔드 · AI 서버 · 추천 · MySQL · RabbitMQ
                                 └─ /data: 데이터 디스크 (서버를 새로 만들어도 남는다)

이미지 저장소(ECR) 3개 · 백업 버킷(S3) · 설정값(Parameter Store) · 로그(CloudWatch) · 월 예산 알림
```

| 경로 | 내용 |
| --- | --- |
| `terraform/bootstrap` | Terraform 상태를 담는 버킷. 처음 한 번만 적용한다 |
| `terraform/live` | 서버, 네트워크, 권한, 저장소, 도메인, 예산 알림 |
| `nginx/aiblockclock.conf` | 서버의 nginx 설정. 서버를 만들 때 한 번 복사된다 |

계정 번호, 상태 파일, `terraform.tfvars`, `backend.hcl`, 비밀값은 저장소에 올리지 않는다.

## 1. 처음 만들기

먼저 있어야 하는 것: AWS 계정, Route 53의 `aiblockclock.kr` 호스팅 영역, Terraform 1.11 이상, AWS CLI.

**로그인과 SSH 키**

```powershell
aws login --profile aiblockclock
aws sts get-caller-identity --profile aiblockclock   # 계정 번호를 꼭 확인한다
$env:AWS_PROFILE = "aiblockclock"
ssh-keygen -t ed25519 -f "$env:USERPROFILE\.ssh\abc-ec2" -C "abc-ec2"
```

**상태 버킷** (`terraform/bootstrap`). 버킷이 아직 없어 처음에는 상태를 컴퓨터에 두고, 만든 뒤 버킷으로 옮긴다.

```powershell
Rename-Item backend.tf backend.tf.off
terraform init
terraform apply                      # 출력 state_bucket 을 적어 둔다
Rename-Item backend.tf.off backend.tf
# ../backend.hcl 을 만들고 한 줄을 넣는다:  bucket = "<state_bucket>"
terraform init -migrate-state -backend-config="../backend.hcl"
```

옮긴 뒤 `terraform plan`이 `No changes`인지 보고, 컴퓨터에 남은 `terraform.tfstate*`를 지운다.

**서버** (`terraform/live`). `terraform.tfvars.example`을 `terraform.tfvars`로 복사해 값을 채운다.

```powershell
terraform init -backend-config="../backend.hcl"
terraform plan -out="live.tfplan"
terraform apply "live.tfplan"
```

첫 부팅 준비에 5~10분 걸린다. 서버의 `/var/log/aiblockclock-bootstrap.log`가 `끝`으로 끝나고 https://app.aiblockclock.kr 이 열리면 된다.

## 2. 설정값

모두 Parameter Store의 `/aiblockclock/main/<환경 변수 이름>`에 둔다.

| 이름 | 넣는 쪽 |
| --- | --- |
| `MYSQL_PASSWORD` · `MYSQL_ROOT_PASSWORD` · `RABBITMQ_PASSWORD` · `SERVICE_TOKEN` | Terraform이 만든다. 상태 파일에 남지 않는다 |
| `BACKUP_BUCKET` | Terraform |
| `LLM_API_KEY` | 사람이 AWS 콘솔(Systems Manager → Parameter Store)에서 `SecureString`으로 만든다 |

`MYSQL_*`와 `RABBITMQ_PASSWORD`는 컨테이너가 처음 켜질 때만 적용된다. 바꾸려면 서버 안의 비밀번호부터 바꾼 뒤 `ssm.tf`의 번호를 올린다.

## 3. 고칠 때

- **서버 크기**: `terraform.tfvars`의 `instance_type`을 `t4g.large`로 바꾸고 적용한다. 서버가 잠깐 멈췄다 켜진다.
- **nginx**: 파일을 고쳐 머지해도 서버에는 반영되지 않는다. certbot이 서버 파일에 443 설정을 넣어 두 파일이 다르기 때문이다. SSH로 들어가 바뀐 부분을 직접 넣고 `sudo nginx -t && sudo systemctl reload nginx`를 실행한다.
- **첫 부팅 스크립트**: 서버를 새로 만들 때만 쓰인다. 새로 만들려면 `terraform apply -replace="aws_instance.app"`. IP와 `/data`는 남고, SSH 호스트 키는 바뀐다.
- **데이터 디스크와 백업 버킷**: 실수로 지우지 못하게 막아 두었다(`prevent_destroy`).
