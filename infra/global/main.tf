# ---------------------------------------------------------------------------
# Module 13: Global Accelerator 로 primary / DR 리전 ALB 앞단 구성
#   - 고정 Anycast IP 2개, 도메인 없이 페일오버 실습 가능
#   - ALB endpoint 의 health 는 ALB target health 를 따른다
#     (해당 리전의 api 태스크가 0개가 되면 endpoint unhealthy -> 다른 리전으로)
# ---------------------------------------------------------------------------
terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.14, < 7.0"
    }
  }
}

# Global Accelerator API 는 us-west-2 에만 존재한다
provider "aws" {
  region = "us-west-2"
}

variable "dr_workspace" {
  type    = string
  default = "dr"
}

variable "primary_traffic_dial" {
  description = "primary 리전 endpoint group 으로 보낼 트래픽 비율(%)"
  type        = number
  default     = 100
}

variable "dr_traffic_dial" {
  type    = number
  default = 100
}

data "terraform_remote_state" "primary" {
  backend = "local"
  config  = { path = "${path.module}/../foundation/terraform.tfstate" }
}

data "terraform_remote_state" "dr" {
  backend = "local"
  config  = { path = "${path.module}/../foundation/terraform.tfstate.d/${var.dr_workspace}/terraform.tfstate" }
}

locals {
  p  = data.terraform_remote_state.primary.outputs
  dr = data.terraform_remote_state.dr.outputs
}

resource "aws_globalaccelerator_accelerator" "this" {
  name            = "${local.p.name}-global"
  ip_address_type = "IPV4"
  enabled         = true
}

resource "aws_globalaccelerator_listener" "http" {
  accelerator_arn = aws_globalaccelerator_accelerator.this.arn
  protocol        = "TCP"
  client_affinity = "NONE"

  port_range {
    from_port = 80
    to_port   = 80
  }
}

resource "aws_globalaccelerator_endpoint_group" "primary" {
  listener_arn            = aws_globalaccelerator_listener.http.arn
  endpoint_group_region   = local.p.region
  traffic_dial_percentage = var.primary_traffic_dial

  endpoint_configuration {
    endpoint_id                    = local.p.alb_arn
    weight                         = 100
    client_ip_preservation_enabled = true
  }
}

resource "aws_globalaccelerator_endpoint_group" "dr" {
  listener_arn            = aws_globalaccelerator_listener.http.arn
  endpoint_group_region   = local.dr.region
  traffic_dial_percentage = var.dr_traffic_dial

  endpoint_configuration {
    endpoint_id                    = local.dr.alb_arn
    weight                         = 100
    client_ip_preservation_enabled = true
  }
}

output "global_dns" {
  value = "http://${aws_globalaccelerator_accelerator.this.dns_name}"
}

output "static_ips" {
  value = aws_globalaccelerator_accelerator.this.ip_sets[0].ip_addresses
}
