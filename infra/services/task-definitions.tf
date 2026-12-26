locals {
  runtime_platform = {
    operating_system_family = "LINUX"
    cpu_architecture        = local.arch
  }

  # 하드닝 옵션 (Lab 7)
  # (조건식 양쪽 객체 타입이 달라 jsonencode/jsondecode로 감싼다)
  hardening = jsondecode(var.enable_hardening ? jsonencode({
    readonlyRootFilesystem = true
    user                   = "10001:10001"
    mountPoints            = [{ sourceVolume = "tmp", containerPath = "/tmp", readOnly = false }]
    linuxParameters = {
      initProcessEnabled = true
      capabilities       = { drop = ["ALL"] }
    }
    }) : jsonencode({
    readonlyRootFilesystem = false
    linuxParameters        = { initProcessEnabled = true }
  }))

  # 로그 드라이버 (Lab 5에서 FireLens로 전환)
  log_config = {
    for svc in ["api", "inventory", "worker"] : svc => jsondecode(var.enable_firelens ? jsonencode({
      logDriver = "awsfirelens"
      options = {
        Name              = "cloudwatch_logs"
        region            = local.region
        log_group_name    = aws_cloudwatch_log_group.app[svc].name
        log_stream_prefix = "firelens/"
        auto_create_group = "false"
      }
      }) : jsonencode({
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.app[svc].name
        awslogs-region        = local.region
        awslogs-stream-prefix = svc
        # non-blocking: 로그 백엔드 장애가 앱 stdout write를 막지 않도록 (대신 버퍼 초과 시 유실)
        mode            = "non-blocking"
        max-buffer-size = "25m"
      }
    }))
  }

  log_router = {
    name      = "log-router"
    image     = local.router_image
    essential = true
    user      = "0"
    firelensConfiguration = {
      type = "fluentbit"
      options = {
        "config-file-type"        = "file"
        "config-file-value"       = "/fluent-bit/etc/extra.conf"
        "enable-ecs-log-metadata" = "true"
      }
    }
    memoryReservation = 64
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.app["firelens"].name
        awslogs-region        = local.region
        awslogs-stream-prefix = "router"
      }
    }
  }

  firelens_depends = var.enable_firelens ? { dependsOn = [{ containerName = "log-router", condition = "START" }] } : {}
}

# ---------------------------------------------------------------------------
# api
# ---------------------------------------------------------------------------
resource "aws_ecs_task_definition" "api" {
  family                   = "${local.name}-api"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE", "EC2"]
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.api_task.arn

  runtime_platform {
    operating_system_family = local.runtime_platform.operating_system_family
    cpu_architecture        = local.runtime_platform.cpu_architecture
  }

  volume {
    name = "tmp"
  }

  container_definitions = jsonencode(concat(
    [merge(
      {
        name      = "api"
        image     = local.api_image
        essential = true
        portMappings = [{
          name          = "http"
          containerPort = 8080
          protocol      = "tcp"
          appProtocol   = "http"
        }]
        environment = [
          { name = "APP_VERSION", value = coalesce(var.api_image_tag, var.image_tag) },
          { name = "INVENTORY_URL", value = "http://inventory:8080" },
          { name = "QUEUE_URL", value = aws_sqs_queue.orders.url },
          { name = "FAIL_RATE", value = tostring(var.api_fail_rate) },
          { name = "AWS_REGION", value = local.region },
          # EC2 + ECS_AWSVPC_BLOCK_IMDS=true 환경에서는 SDK 가 IMDS 로 리전을 찾지 못한다 (Fargate 는 자동 주입)
          { name = "AWS_DEFAULT_REGION", value = local.region },
        ]
        healthCheck = {
          command     = ["CMD-SHELL", "python -c \"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2)\" || exit 1"]
          interval    = 10
          timeout     = 3
          retries     = 3
          startPeriod = 10
        }
        stopTimeout      = 30
        logConfiguration = local.log_config["api"]
      },
      local.hardening,
      local.firelens_depends,
    )],
    var.enable_firelens ? [local.log_router] : [],
  ))
}

# ---------------------------------------------------------------------------
# inventory (Service Connect server)
# ---------------------------------------------------------------------------
resource "aws_ecs_task_definition" "inventory" {
  family                   = "${local.name}-inventory"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE", "EC2"]
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.inventory_task.arn

  runtime_platform {
    operating_system_family = local.runtime_platform.operating_system_family
    cpu_architecture        = local.runtime_platform.cpu_architecture
  }

  volume {
    name = "tmp"
  }

  container_definitions = jsonencode(concat(
    [merge(
      {
        name      = "inventory"
        image     = local.inventory_image
        essential = true
        portMappings = [{
          name          = "http"
          containerPort = 8080
          protocol      = "tcp"
          appProtocol   = "http"
        }]
        environment = [
          { name = "LATENCY_MS", value = "20" },
        ]
        # 값은 태스크 시작 시점에 execution role로 조회되어 환경변수로 주입된다
        secrets = [
          { name = "DB_PASSWORD", valueFrom = aws_secretsmanager_secret.inventory_db.arn },
        ]
        healthCheck = {
          command     = ["CMD-SHELL", "python -c \"import urllib.request; urllib.request.urlopen('http://127.0.0.1:8080/health', timeout=2)\" || exit 1"]
          interval    = 10
          timeout     = 3
          retries     = 3
          startPeriod = 10
        }
        stopTimeout      = 30
        logConfiguration = local.log_config["inventory"]
      },
      local.hardening,
      local.firelens_depends,
    )],
    var.enable_firelens ? [local.log_router] : [],
  ))

  depends_on = [aws_iam_role_policy.execution_secrets]
}

# ---------------------------------------------------------------------------
# worker (SQS consumer, Task Scale-in Protection 사용)
# ---------------------------------------------------------------------------
resource "aws_ecs_task_definition" "worker" {
  family                   = "${local.name}-worker"
  network_mode             = "awsvpc"
  requires_compatibilities = ["FARGATE", "EC2"]
  cpu                      = 256
  memory                   = 512
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.worker_task.arn

  runtime_platform {
    operating_system_family = local.runtime_platform.operating_system_family
    cpu_architecture        = local.runtime_platform.cpu_architecture
  }

  volume {
    name = "tmp"
  }

  container_definitions = jsonencode(concat(
    [merge(
      {
        name      = "worker"
        image     = local.worker_image
        essential = true
        environment = [
          { name = "QUEUE_URL", value = aws_sqs_queue.orders.url },
          { name = "PROCESS_SECONDS", value = tostring(var.worker_process_seconds) },
          { name = "AWS_REGION", value = local.region },
          # EC2 + ECS_AWSVPC_BLOCK_IMDS=true 환경에서는 SDK 가 IMDS 로 리전을 찾지 못한다 (Fargate 는 자동 주입)
          { name = "AWS_DEFAULT_REGION", value = local.region },
          { name = "IGNORE_SIGTERM", value = "false" },
        ]
        # SIGTERM 이후 SIGKILL까지의 유예 시간 (Fargate 최대 120초)
        # Fargate Spot 회수 시에도 SIGTERM -> (최대 120초) -> SIGKILL
        stopTimeout      = 120
        logConfiguration = local.log_config["worker"]
      },
      local.hardening,
      local.firelens_depends,
    )],
    var.enable_firelens ? [local.log_router] : [],
  ))
}
