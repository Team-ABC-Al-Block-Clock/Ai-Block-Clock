# 월 비용 예산 알림.
# 기준은 크레딧·환불을 빼기 전 사용액(UnblendedCost)이다 — 크레딧이 얼마나 빨리 줄어드는지 보려고.
# 알림: 실제 50%·80%·100%, 예측 100%. 받는 주소는 terraform.tfvars 의 budget_emails.

locals {
  budget_actual_thresholds = [50, 80, 100]
}

resource "aws_budgets_budget" "monthly" {
  name        = "aiblockclock-monthly"
  budget_type = "COST"
  # AWS가 "50.0" 꼴로 돌려주므로 같은 꼴로 적는다(되읽을 때 차이가 나지 않게).
  limit_amount = format("%.1f", var.budget_limit_usd)
  limit_unit   = "USD"
  time_unit    = "MONTHLY"
  metrics      = ["UnblendedCost"]

  filter_expression {
    not {
      dimensions {
        key    = "RECORD_TYPE"
        values = ["Credit", "Refund"]
      }
    }
  }

  dynamic "notification" {
    for_each = local.budget_actual_thresholds

    content {
      notification_type          = "ACTUAL"
      comparison_operator        = "GREATER_THAN"
      threshold                  = notification.value
      threshold_type             = "PERCENTAGE"
      subscriber_email_addresses = var.budget_emails
    }
  }

  notification {
    notification_type          = "FORECASTED"
    comparison_operator        = "GREATER_THAN"
    threshold                  = 100
    threshold_type             = "PERCENTAGE"
    subscriber_email_addresses = var.budget_emails
  }
}
