resource "aws_sqs_queue" "orders_dlq" {
  name                      = "${local.name}-orders-dlq"
  message_retention_seconds = 1209600
}

resource "aws_sqs_queue" "orders" {
  name                       = "${local.name}-orders"
  visibility_timeout_seconds = 60
  receive_wait_time_seconds  = 10
  message_retention_seconds  = 86400

  redrive_policy = jsonencode({
    deadLetterTargetArn = aws_sqs_queue.orders_dlq.arn
    maxReceiveCount     = 3
  })
}

resource "random_password" "inventory_db" {
  length  = 32
  special = false
}

resource "aws_secretsmanager_secret" "inventory_db" {
  name                    = "${local.name}/inventory/db-password"
  recovery_window_in_days = 0
}

resource "aws_secretsmanager_secret_version" "inventory_db" {
  secret_id     = aws_secretsmanager_secret.inventory_db.id
  secret_string = random_password.inventory_db.result
}
