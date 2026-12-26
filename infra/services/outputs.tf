output "alb_url" {
  value = "http://${local.f.alb_dns_name}"
}

output "alb_test_url" {
  value = "http://${local.f.alb_dns_name}:8080"
}

output "cluster_name" {
  value = local.cluster_name
}

output "orders_queue_url" {
  value = aws_sqs_queue.orders.url
}

output "orders_dlq_url" {
  value = aws_sqs_queue.orders_dlq.url
}

output "execution_role_name" {
  value = aws_iam_role.execution.name
}

output "target_groups" {
  value = { for k, v in aws_lb_target_group.api : k => v.arn }
}

output "inventory_security_group_id" {
  value = aws_security_group.inventory.id
}

output "api_security_group_id" {
  value = aws_security_group.api.id
}

output "execution_role_arn" {
  value = aws_iam_role.execution.arn
}

output "worker_security_group_id" {
  value = aws_security_group.worker.id
}
