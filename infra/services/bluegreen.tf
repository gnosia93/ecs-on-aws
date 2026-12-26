# ---------------------------------------------------------------------------
# Native Blue/Green lifecycle hook
#  POST_TEST_TRAFFIC_SHIFT 단계에서 test listener(:8080) 로 green 리비전을 검증한다.
#  Lambda 응답 hookStatus: SUCCEEDED | FAILED | IN_PROGRESS
# ---------------------------------------------------------------------------
data "archive_file" "bg_hook" {
  type        = "zip"
  source_file = "${path.module}/lambda/bg_hook.py"
  output_path = "${path.module}/.build/bg_hook.zip"
}

resource "aws_iam_role" "bg_hook" {
  name = "${local.name}-bg-hook"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "lambda.amazonaws.com" }
      Action    = "sts:AssumeRole"
    }]
  })
}

resource "aws_iam_role_policy_attachment" "bg_hook" {
  role       = aws_iam_role.bg_hook.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AWSLambdaVPCAccessExecutionRole"
}

resource "aws_security_group" "bg_hook" {
  name        = "${local.name}-bg-hook"
  description = "blue/green lifecycle hook lambda"
  vpc_id      = local.f.vpc_id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_cloudwatch_log_group" "bg_hook" {
  name              = "/aws/lambda/${local.name}-bg-hook"
  retention_in_days = 7
}

resource "aws_lambda_function" "bg_hook" {
  function_name    = "${local.name}-bg-hook"
  role             = aws_iam_role.bg_hook.arn
  runtime          = "python3.12"
  handler          = "bg_hook.handler"
  filename         = data.archive_file.bg_hook.output_path
  source_code_hash = data.archive_file.bg_hook.output_base64sha256
  timeout          = 60

  vpc_config {
    subnet_ids         = local.f.private_subnet_ids
    security_group_ids = [aws_security_group.bg_hook.id]
  }

  environment {
    variables = {
      TEST_URL        = "http://${local.f.alb_dns_name}:8080"
      SAMPLES         = "30"
      MAX_ERROR_RATIO = "0.05"
    }
  }

  depends_on = [
    aws_cloudwatch_log_group.bg_hook,
    aws_iam_role_policy_attachment.bg_hook,
  ]
}
