# AI Block Clock 인프라

리전은 모두 서울(`ap-northeast-2`)이다. 서버와 네트워크는 Terraform으로 만들고, 서비스는 GitHub Actions의 **배포** 워크플로로 올린다.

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
| `compose.yaml` | 컨테이너 다섯 개의 운영 구성 |
| `deploy-remote.sh` | 서버에서 도는 배포 스크립트. 실패하면 앞 버전으로 되돌린다 |
| `backup.sh` | DB를 S3에 백업한다. 매일 새벽 4시와 배포 직전에 돈다 |
| `../.github/workflows/deploy.yml` | 이미지와 화면을 만들어 서버로 보내는 워크플로 |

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

## 4. 배포

**처음 한 번** (서버를 만든 뒤)

1. 저장소 Settings → Environments에서 `production`을 만들고, Deployment branches를 `main`만으로 정한다. 배포 역할이 이 환경만 믿으므로 이 설정이 곧 배포 권한이다.
2. 그 환경에 Secrets 4개를 넣는다.

| 이름 | 값 |
| --- | --- |
| `AWS_DEPLOY_ROLE_ARN` | `terraform output github_deploy_role_arn` |
| `EC2_HOST` | `terraform output server_ip` |
| `EC2_PRIVATE_KEY` | `~/.ssh/abc-ec2` 파일 내용 전체 |
| `EC2_KNOWN_HOSTS` | `<서버 IP> ssh-ed25519 <서버 호스트 공개 키>` 한 줄. EC2 콘솔의 시스템 로그에 나온 지문과 맞는지 확인하고 넣는다 |

3. Parameter Store에 `LLM_API_KEY`를 넣는다(2장).

**배포와 되돌리기**: Actions → 배포 → Run workflow. 커밋을 비우면 `main`의 최신 커밋을 올리고, 예전 커밋 SHA를 적으면 그 버전으로 되돌린다. 서버가 한 대라 바꾸는 동안 잠깐 접속이 끊긴다.

- 다섯 컨테이너가 모두 정상이 되어야 끝난다. 아니면 서버가 앞 버전으로 되돌리고 워크플로가 실패로 끝난다.
- 설정값만 바꿨을 때도 같은 워크플로를 다시 실행한다.
- 되돌려도 DB는 되돌아가지 않는다. DB 구조가 바뀐 배포를 되돌릴 때는 배포 직전 백업을 쓸지 먼저 정한다.
- 첫 배포가 잘 끝나면 `deploy.yml`에 `push: branches: [main]`을 더해 머지할 때마다 배포되게 한다.

로그는 CloudWatch의 `/aiblockclock/app`(14일)이나 서버의 `docker logs aiblockclock-backend-1`에서, 배포 기록은 `/opt/aiblockclock/deploy-history.log`에서 본다.

## 5. DB 백업과 되살리기

백업은 `s3://<백업 버킷>/mysql/`에 30일 동안 남는다. 버킷 이름은 `terraform output backup_bucket`으로 본다. 업로드한 파일과 실행 결과(`/data/files`, `/data/results`)는 백업에 들어 있지 않다.

```bash
systemctl list-timers aiblockclock-backup.timer    # 다음 백업 시각
journalctl -u aiblockclock-backup.service -n 5     # 마지막 백업 결과
```

되살리기는 서버에서 한다. 지금 DB의 내용은 지워지므로, 먼저 `sudo systemctl start aiblockclock-backup.service`로 지금 상태를 한 번 더 백업한다.

```bash
aws s3 ls s3://<백업 버킷>/mysql/
aws s3 cp s3://<백업 버킷>/mysql/<파일> /tmp/restore.sql.gz
docker stop aiblockclock-backend-1 aiblockclock-ai-runtime-1
docker exec aiblockclock-mysql-1 sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot -e "DROP DATABASE ai_block_clock"'
gunzip -c /tmp/restore.sql.gz | docker exec -i aiblockclock-mysql-1 sh -c 'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -uroot'
docker start aiblockclock-backend-1 aiblockclock-ai-runtime-1
rm /tmp/restore.sql.gz
```
