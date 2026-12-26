# ---------------------------------------------------------------------------
# ECS Exec 세션 암호화 / 감사 로그
# ---------------------------------------------------------------------------
resource "aws_kms_key" "exec" {
  description             = "${var.name} ECS Exec session encryption"
  deletion_window_in_days = 7
  enable_key_rotation     = true
}

resource "aws_kms_alias" "exec" {
  name          = "alias/${var.name}-exec"
  target_key_id = aws_kms_key.exec.key_id
}

resource "aws_cloudwatch_log_group" "exec_audit" {
  name              = "/ecs/${var.name}/exec-audit"
  retention_in_days = 30
}

# Service Connect 용 Cloud Map HTTP namespace (DNS 레코드를 만들지 않는다)
resource "aws_service_discovery_http_namespace" "this" {
  name        = "${var.name}.local"
  description = "Service Connect namespace for ${var.name}"
}

resource "aws_ecs_cluster" "this" {
  name = var.name

  # Container Insights with enhanced observability: 태스크/컨테이너 단위 메트릭
  setting {
    name  = "containerInsights"
    value = "enhanced"
  }

  configuration {
    execute_command_configuration {
      kms_key_id = aws_kms_key.exec.arn
      logging    = "OVERRIDE"

      log_configuration {
        cloud_watch_log_group_name     = aws_cloudwatch_log_group.exec_audit.name
        cloud_watch_encryption_enabled = false
      }
    }
  }

  service_connect_defaults {
    namespace = aws_service_discovery_http_namespace.this.arn
  }
}

resource "aws_ecs_cluster_capacity_providers" "this" {
  cluster_name = aws_ecs_cluster.this.name

  capacity_providers = [
    "FARGATE",
    "FARGATE_SPOT",
    aws_ecs_capacity_provider.ec2.name,
  ]

  # 서비스가 capacityProviderStrategy를 명시하지 않으면 사용되는 기본 전략
  default_capacity_provider_strategy {
    capacity_provider = "FARGATE"
    base              = 0
    weight            = 1
  }
}
