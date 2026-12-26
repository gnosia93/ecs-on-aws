# ---------------------------------------------------------------------------
# Execution Role vs Task Role
#  - Execution role: ECS agent / Fargate가 "태스크를 띄우기 위해" 사용
#      (ECR pull, CloudWatch Logs 쓰기, Secrets Manager 값 주입)
#  - Task role     : 컨테이너 안의 애플리케이션 코드가 사용 (SQS, ECS Exec 등)
#
# Trust policy에 aws:SourceAccount / aws:SourceArn 조건을 넣어
# confused deputy 문제를 방지한다.
# ---------------------------------------------------------------------------
data "aws_iam_policy_document" "ecs_tasks_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
    condition {
      test     = "StringEquals"
      variable = "aws:SourceAccount"
      values   = [local.account]
    }
    condition {
      test     = "ArnLike"
      variable = "aws:SourceArn"
      values   = ["arn:aws:ecs:${local.region}:${local.account}:*"]
    }
  }
}

resource "aws_iam_role" "execution" {
  name               = "${local.name}-task-execution"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

# Lab 8 시나리오 2에서 이 정책을 "실수로" 삭제한다.
resource "aws_iam_role_policy" "execution_secrets" {
  name = "read-inventory-secret"
  role = aws_iam_role.execution.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["secretsmanager:GetSecretValue"]
      Resource = [aws_secretsmanager_secret.inventory_db.arn]
    }]
  })
}

# Pull-through cache: 캐시 리포지토리가 아직 없을 때 첫 pull 이 리포지토리 생성 + upstream import 를 수행한다
resource "aws_iam_role_policy" "execution_pull_through" {
  name = "ecr-pull-through-cache"
  role = aws_iam_role.execution.id

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["ecr:CreateRepository", "ecr:BatchImportUpstreamImage"]
      Resource = ["arn:aws:ecr:${local.region}:${local.account}:repository/ecr-public/*"]
    }]
  })
}

# --- ECS Exec 공통 권한 (task role 에 필요) ----------------------------------
data "aws_iam_policy_document" "exec" {
  statement {
    sid = "SSMMessages"
    actions = [
      "ssmmessages:CreateControlChannel",
      "ssmmessages:CreateDataChannel",
      "ssmmessages:OpenControlChannel",
      "ssmmessages:OpenDataChannel",
    ]
    resources = ["*"]
  }
  statement {
    sid       = "ExecAuditLogs"
    actions   = ["logs:DescribeLogGroups"]
    resources = ["*"]
  }
  statement {
    sid = "ExecAuditLogStream"
    actions = [
      "logs:CreateLogStream",
      "logs:DescribeLogStreams",
      "logs:PutLogEvents",
    ]
    resources = ["arn:aws:logs:${local.region}:${local.account}:log-group:${local.f.exec_audit_log_group}:*"]
  }
  statement {
    sid       = "ExecKms"
    actions   = ["kms:Decrypt"]
    resources = [local.f.exec_kms_key_arn]
  }
}

# --- api ------------------------------------------------------------------
resource "aws_iam_role" "api_task" {
  name               = "${local.name}-api-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json
}

resource "aws_iam_role_policy" "api_task" {
  name = "app"
  role = aws_iam_role.api_task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["sqs:SendMessage", "sqs:GetQueueAttributes"]
      Resource = [aws_sqs_queue.orders.arn]
    }]
  })
}

resource "aws_iam_role_policy" "api_exec" {
  name   = "ecs-exec"
  role   = aws_iam_role.api_task.id
  policy = data.aws_iam_policy_document.exec.json
}

# --- inventory -------------------------------------------------------------
resource "aws_iam_role" "inventory_task" {
  name               = "${local.name}-inventory-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json
}

resource "aws_iam_role_policy" "inventory_exec" {
  name   = "ecs-exec"
  role   = aws_iam_role.inventory_task.id
  policy = data.aws_iam_policy_document.exec.json
}

# --- worker ----------------------------------------------------------------
resource "aws_iam_role" "worker_task" {
  name               = "${local.name}-worker-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_tasks_assume.json
}

resource "aws_iam_role_policy" "worker_task" {
  name = "app"
  role = aws_iam_role.worker_task.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Action = [
        "sqs:ReceiveMessage",
        "sqs:DeleteMessage",
        "sqs:ChangeMessageVisibility",
        "sqs:GetQueueAttributes",
      ]
      Resource = [aws_sqs_queue.orders.arn]
      }, {
      # Task Scale-in Protection 엔드포인트($ECS_AGENT_URI/task-protection/v1/state)는
      # ECS agent 가 *task role* 자격 증명으로 UpdateTaskProtection API 를 대신 호출한다.
      # 이 권한이 없으면 엔드포인트가 HTTP 400 (AccessDeniedException) 을 돌려준다.
      Effect   = "Allow"
      Action   = ["ecs:UpdateTaskProtection", "ecs:GetTaskProtection"]
      Resource = ["arn:aws:ecs:${local.region}:${local.account}:task/${local.cluster_name}/*"]
    }]
  })
}

resource "aws_iam_role_policy" "worker_exec" {
  name   = "ecs-exec"
  role   = aws_iam_role.worker_task.id
  policy = data.aws_iam_policy_document.exec.json
}

# ---------------------------------------------------------------------------
# ECS Infrastructure Role (Native Blue/Green)
#  - ECS가 ALB listener rule 가중치를 변경하고 lifecycle hook Lambda를 호출할 때 사용
# ---------------------------------------------------------------------------
resource "aws_iam_role" "ecs_infrastructure" {
  name = "${local.name}-ecs-infrastructure"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = local.account }
      }
    }]
  })
}

resource "aws_iam_role_policy_attachment" "ecs_infrastructure_lb" {
  role       = aws_iam_role.ecs_infrastructure.name
  policy_arn = "arn:aws:iam::aws:policy/AmazonECSInfrastructureRolePolicyForLoadBalancers"
}

resource "aws_iam_role_policy" "ecs_infrastructure_hook" {
  name = "invoke-lifecycle-hook"
  role = aws_iam_role.ecs_infrastructure.id
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["lambda:InvokeFunction"]
      Resource = [aws_lambda_function.bg_hook.arn]
    }]
  })
}

# --- FireLens (Lab 5) --------------------------------------------------------
# awsfirelens 드라이버를 쓰면 로그를 보내는 주체는 ECS agent 가 아니라
# 태스크 안의 Fluent Bit 컨테이너다. 즉 execution role 이 아닌 *task role* 에
# CloudWatch Logs 쓰기 권한이 있어야 한다. (없으면 CreateLogStream AccessDenied)
resource "aws_iam_role_policy" "firelens" {
  for_each = {
    api       = aws_iam_role.api_task.id
    inventory = aws_iam_role.inventory_task.id
    worker    = aws_iam_role.worker_task.id
  }
  name = "firelens-cloudwatch-logs"
  role = each.value

  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect   = "Allow"
      Action   = ["logs:CreateLogStream", "logs:DescribeLogStreams", "logs:PutLogEvents"]
      Resource = ["${aws_cloudwatch_log_group.app[each.key].arn}:*"]
    }]
  })
}
