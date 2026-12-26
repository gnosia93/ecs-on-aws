resource "aws_security_group" "api" {
  name        = "${local.name}-api"
  description = "api tasks"
  vpc_id      = local.f.vpc_id
}

resource "aws_vpc_security_group_ingress_rule" "api_from_alb" {
  security_group_id            = aws_security_group.api.id
  referenced_security_group_id = local.f.alb_security_group_id
  from_port                    = 8080
  to_port                      = 8080
  ip_protocol                  = "tcp"
  description                  = "ALB to api"
}

resource "aws_vpc_security_group_egress_rule" "api_all" {
  security_group_id = aws_security_group.api.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

resource "aws_security_group" "inventory" {
  name        = "${local.name}-inventory"
  description = "inventory tasks"
  vpc_id      = local.f.vpc_id
}

# Service Connect: 클라이언트(api) Envoy -> 서버(inventory) 태스크 ENI 의 containerPort로 들어온다.
# Lab 8 시나리오 7에서 이 규칙을 삭제한다.
resource "aws_vpc_security_group_ingress_rule" "inventory_from_api" {
  security_group_id            = aws_security_group.inventory.id
  referenced_security_group_id = aws_security_group.api.id
  from_port                    = 8080
  to_port                      = 8080
  ip_protocol                  = "tcp"
  description                  = "api to inventory (Service Connect)"
}

resource "aws_vpc_security_group_egress_rule" "inventory_all" {
  security_group_id = aws_security_group.inventory.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

resource "aws_security_group" "worker" {
  name        = "${local.name}-worker"
  description = "worker tasks (egress only)"
  vpc_id      = local.f.vpc_id
}

resource "aws_vpc_security_group_egress_rule" "worker_all" {
  security_group_id = aws_security_group.worker.id
  cidr_ipv4         = "0.0.0.0/0"
  ip_protocol       = "-1"
}

resource "aws_cloudwatch_log_group" "app" {
  for_each          = toset(["api", "inventory", "worker", "firelens", "service-connect"])
  name              = "/ecs/${local.name}/${each.value}"
  retention_in_days = 7
}
