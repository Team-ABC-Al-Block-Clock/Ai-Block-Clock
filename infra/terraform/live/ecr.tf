# 이미지 저장소 3개. 태그는 커밋 SHA만 쓰고 덮어쓰지 못하게 한다(같은 태그 = 같은 이미지).
# 되돌리기는 예전 SHA 태그로 다시 배포하는 것이다.
resource "aws_ecr_repository" "app" {
  for_each = local.image_names

  name                 = "aiblockclock/${each.key}"
  image_tag_mutability = "IMMUTABLE"
  force_delete         = false

  image_scanning_configuration {
    scan_on_push = true
  }

  encryption_configuration {
    encryption_type = "AES256"
  }
}

# 추천 이미지는 모델이 들어 있어 크다. 되돌릴 만큼만 남긴다.
resource "aws_ecr_lifecycle_policy" "app" {
  for_each = aws_ecr_repository.app

  repository = each.value.name

  policy = jsonencode({
    rules = [
      {
        rulePriority = 1
        description  = "Expire untagged images after 1 day"
        selection = {
          tagStatus   = "untagged"
          countType   = "sinceImagePushed"
          countUnit   = "days"
          countNumber = 1
        }
        action = { type = "expire" }
      },
      {
        rulePriority = 2
        description  = "Keep the 5 most recent images"
        selection = {
          tagStatus   = "any"
          countType   = "imageCountMoreThan"
          countNumber = 5
        }
        action = { type = "expire" }
      },
    ]
  })
}
