output "region" { value = var.region }
output "name" { value = var.name }
output "account_id" { value = data.aws_caller_identity.current.account_id }
output "cpu_architecture" { value = var.cpu_architecture }

output "vpc_id" { value = aws_vpc.this.id }
output "vpc_cidr" { value = var.vpc_cidr }
output "private_subnet_ids" { value = aws_subnet.private[*].id }
output "public_subnet_ids" { value = aws_subnet.public[*].id }
output "nat_public_ip" { value = aws_eip.nat.public_ip }

output "cluster_name" { value = aws_ecs_cluster.this.name }
output "cluster_arn" { value = aws_ecs_cluster.this.arn }
output "ec2_capacity_provider" { value = aws_ecs_capacity_provider.ec2.name }
output "ec2_asg_name" { value = aws_autoscaling_group.ecs.name }
output "service_connect_namespace_arn" { value = aws_service_discovery_http_namespace.this.arn }

output "alb_arn" { value = aws_lb.this.arn }
output "alb_arn_suffix" { value = aws_lb.this.arn_suffix }
output "alb_dns_name" { value = aws_lb.this.dns_name }
output "alb_security_group_id" { value = aws_security_group.alb.id }
output "prod_listener_arn" { value = aws_lb_listener.prod.arn }
output "test_listener_arn" { value = aws_lb_listener.test.arn }

output "exec_kms_key_arn" { value = aws_kms_key.exec.arn }
output "exec_audit_log_group" { value = aws_cloudwatch_log_group.exec_audit.name }

output "ecr_repository_urls" {
  value = local.ecr_urls
}

output "ecr_registry" { value = local.registry }
output "private_route_table_id" { value = aws_route_table.private.id }
output "ecs_instance_role_arn" { value = aws_iam_role.ecs_instance.arn }
