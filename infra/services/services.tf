# ---------------------------------------------------------------------------
# api: ALB + Service Connect client
# ---------------------------------------------------------------------------
resource "aws_ecs_service" "api" {
  name            = "api"
  cluster         = local.cluster_arn
  task_definition = aws_ecs_task_definition.api.arn
  desired_count   = var.api_desired_count

  enable_execute_command  = true
  enable_ecs_managed_tags = true
  propagate_tags          = "SERVICE"

  # capacity provider strategy / placement 변경을 즉시 반영
  force_new_deployment = true

  # 앱 기동 + 첫 ALB health check 통과 전까지 ELB health check 실패를 무시
  health_check_grace_period_seconds = 30

  availability_zone_rebalancing = "ENABLED"

  dynamic "capacity_provider_strategy" {
    for_each = local.capacity_strategies[var.api_capacity]
    content {
      capacity_provider = capacity_provider_strategy.value.capacity_provider
      base              = capacity_provider_strategy.value.base
      weight            = capacity_provider_strategy.value.weight
    }
  }

  # placement 전략은 EC2 capacity 에서만 의미가 있다 (Fargate는 AZ spread가 기본)
  dynamic "ordered_placement_strategy" {
    for_each = var.api_capacity == "ec2" ? local.placement_strategies[var.api_placement] : []
    content {
      type  = ordered_placement_strategy.value.type
      field = ordered_placement_strategy.value.field
    }
  }

  network_configuration {
    subnets          = local.f.private_subnet_ids
    security_groups  = [aws_security_group.api.id]
    assign_public_ip = false
  }

  load_balancer {
    target_group_arn = aws_lb_target_group.api["blue"].arn
    container_name   = "api"
    container_port   = 8080

    dynamic "advanced_configuration" {
      for_each = local.is_bg ? [1] : []
      content {
        alternate_target_group_arn = aws_lb_target_group.api["green"].arn
        production_listener_rule   = aws_lb_listener_rule.api_prod.arn
        test_listener_rule         = aws_lb_listener_rule.api_test.arn
        role_arn                   = aws_iam_role.ecs_infrastructure.arn
      }
    }
  }

  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200

  deployment_configuration {
    strategy             = var.api_deployment_strategy
    bake_time_in_minutes = local.is_bg ? var.bake_time_minutes : null

    dynamic "lifecycle_hook" {
      for_each = local.is_bg && var.enable_bg_lifecycle_hook ? [1] : []
      content {
        hook_target_arn  = aws_lambda_function.bg_hook.arn
        role_arn         = aws_iam_role.ecs_infrastructure.arn
        lifecycle_stages = ["POST_TEST_TRAFFIC_SHIFT"]
      }
    }
  }

  # 롤링 배포: 새 태스크가 반복적으로 실패하면 자동 롤백
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  dynamic "alarms" {
    for_each = var.enable_alarm_rollback ? [1] : []
    content {
      alarm_names = [aws_cloudwatch_metric_alarm.api_5xx.alarm_name]
      enable      = true
      rollback    = true
    }
  }

  service_connect_configuration {
    enabled   = true
    namespace = local.f.service_connect_namespace_arn

    log_configuration {
      log_driver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.app["service-connect"].name
        awslogs-region        = local.region
        awslogs-stream-prefix = "api"
      }
    }
  }

  lifecycle {
    ignore_changes = [desired_count]
  }

  depends_on = [
    aws_lb_listener_rule.api_prod,
    aws_lb_listener_rule.api_test,
    aws_ecs_service.inventory,
    aws_iam_role_policy_attachment.ecs_infrastructure_lb,
    aws_iam_role_policy.ecs_infrastructure_hook,
  ]
}

# ---------------------------------------------------------------------------
# inventory: Service Connect server (discovery name: inventory)
# ---------------------------------------------------------------------------
resource "aws_ecs_service" "inventory" {
  name            = "inventory"
  cluster         = local.cluster_arn
  task_definition = aws_ecs_task_definition.inventory.arn
  desired_count   = 2

  enable_execute_command        = true
  enable_ecs_managed_tags       = true
  propagate_tags                = "SERVICE"
  availability_zone_rebalancing = "ENABLED"

  capacity_provider_strategy {
    capacity_provider = "FARGATE"
    weight            = 1
  }

  network_configuration {
    subnets          = local.f.private_subnet_ids
    security_groups  = [aws_security_group.inventory.id]
    assign_public_ip = false
  }

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  service_connect_configuration {
    enabled   = true
    namespace = local.f.service_connect_namespace_arn

    service {
      port_name      = "http"
      discovery_name = "inventory"

      client_alias {
        port     = 8080
        dns_name = "inventory"
      }

      timeout {
        per_request_timeout_seconds = 5
      }
    }

    log_configuration {
      log_driver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.app["service-connect"].name
        awslogs-region        = local.region
        awslogs-stream-prefix = "inventory"
      }
    }
  }
}

# ---------------------------------------------------------------------------
# worker: SQS consumer on Fargate Spot (base 1은 On-Demand)
# ---------------------------------------------------------------------------
resource "aws_ecs_service" "worker" {
  name            = "worker"
  cluster         = local.cluster_arn
  task_definition = aws_ecs_task_definition.worker.arn
  desired_count   = 1

  enable_execute_command  = true
  enable_ecs_managed_tags = true
  propagate_tags          = "SERVICE"

  capacity_provider_strategy {
    capacity_provider = "FARGATE"
    base              = 1
    weight            = 1
  }

  capacity_provider_strategy {
    capacity_provider = "FARGATE_SPOT"
    base              = 0
    weight            = 3
  }

  network_configuration {
    subnets          = local.f.private_subnet_ids
    security_groups  = [aws_security_group.worker.id]
    assign_public_ip = false
  }

  # 배포 중에도 처리량이 떨어지지 않도록
  deployment_minimum_healthy_percent = 100
  deployment_maximum_percent         = 200

  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }

  lifecycle {
    ignore_changes = [desired_count]
  }
}
