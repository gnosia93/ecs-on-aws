# ---------------------------------------------------------------------------
# api 용 Target Group 2개 (blue / green)
#  - ROLLING 일 때는 blue만 사용
#  - BLUE_GREEN 일 때 ECS가 listener rule 가중치를 blue<->green 으로 전환
# ---------------------------------------------------------------------------
resource "aws_lb_target_group" "api" {
  for_each = toset(["blue", "green"])

  name        = "${local.name}-api-${each.value}"
  port        = 8080
  protocol    = "HTTP"
  target_type = "ip"
  vpc_id      = local.f.vpc_id

  # 기본값 300초. 이 값만큼 롤링 배포의 각 단계가 지연된다.
  # 앱의 graceful shutdown 시간(uvicorn --timeout-graceful-shutdown)보다 약간 크게.
  deregistration_delay = 30

  health_check {
    path                = "/health"
    interval            = 10
    timeout             = 5
    healthy_threshold   = 2
    unhealthy_threshold = 3
    matcher             = "200"
  }
}

resource "aws_lb_listener_rule" "api_prod" {
  listener_arn = local.f.prod_listener_arn
  priority     = 10

  action {
    type = "forward"
    forward {
      target_group {
        arn    = aws_lb_target_group.api["blue"].arn
        weight = 100
      }
      target_group {
        arn    = aws_lb_target_group.api["green"].arn
        weight = 0
      }
    }
  }

  condition {
    path_pattern { values = ["/*"] }
  }

  lifecycle {
    # Blue/Green 배포 중 ECS가 가중치를 바꾸므로 Terraform이 되돌리지 않게 한다
    ignore_changes = [action]
  }
}

resource "aws_lb_listener_rule" "api_test" {
  listener_arn = local.f.test_listener_arn
  priority     = 10

  action {
    type = "forward"
    forward {
      target_group {
        arn    = aws_lb_target_group.api["blue"].arn
        weight = 100
      }
      target_group {
        arn    = aws_lb_target_group.api["green"].arn
        weight = 0
      }
    }
  }

  condition {
    path_pattern { values = ["/*"] }
  }

  lifecycle {
    ignore_changes = [action]
  }
}

# ---------------------------------------------------------------------------
# 배포 롤백용 알람: ALB 의 target 5xx 비율
# ---------------------------------------------------------------------------
resource "aws_cloudwatch_metric_alarm" "api_5xx" {
  alarm_name          = "${local.name}-api-5xx-rate"
  alarm_description   = "api target 5xx rate > 5% (deployment rollback trigger)"
  comparison_operator = "GreaterThanThreshold"
  threshold           = 5
  evaluation_periods  = 2
  datapoints_to_alarm = 2
  treat_missing_data  = "notBreaching"

  metric_query {
    id          = "rate"
    expression  = "IF(req > 20, 100 * err / req, 0)"
    label       = "5xx rate (%)"
    return_data = true
  }

  metric_query {
    id = "err"
    metric {
      namespace   = "AWS/ApplicationELB"
      metric_name = "HTTPCode_Target_5XX_Count"
      period      = 60
      stat        = "Sum"
      dimensions  = { LoadBalancer = local.f.alb_arn_suffix }
    }
  }

  metric_query {
    id = "req"
    metric {
      namespace   = "AWS/ApplicationELB"
      metric_name = "RequestCount"
      period      = 60
      stat        = "Sum"
      dimensions  = { LoadBalancer = local.f.alb_arn_suffix }
    }
  }
}
