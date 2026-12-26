variable "region" {
  description = "워크샵 리전"
  type        = string
  default     = "ap-northeast-2"
}

variable "name" {
  description = "모든 리소스 이름 prefix"
  type        = string
  default     = "ecs-ws"
}

variable "vpc_cidr" {
  type    = string
  default = "10.20.0.0/16"
}

variable "az_count" {
  description = "사용할 AZ 수 (비용 vs 가용성 트레이드오프)"
  type        = number
  default     = 2
}

variable "cpu_architecture" {
  description = "X86_64 | ARM64. EC2 Capacity Provider AMI와 Task Definition runtimePlatform에 함께 사용"
  type        = string
  default     = "X86_64"

  validation {
    condition     = contains(["X86_64", "ARM64"], var.cpu_architecture)
    error_message = "cpu_architecture는 X86_64 또는 ARM64 이어야 합니다."
  }
}

variable "ec2_instance_type" {
  description = "EC2 Capacity Provider 인스턴스 타입 (ARM64면 m7g.large 등으로 변경)"
  type        = string
  default     = "m6i.large"
}

variable "ec2_max_size" {
  type    = number
  default = 6
}

variable "enable_vpc_endpoints" {
  description = "ECR/Logs/SSM/SecretsManager Interface Endpoint + S3 Gateway Endpoint"
  type        = bool
  default     = true
}

variable "allowed_ingress_cidrs" {
  description = "ALB에 접근 가능한 CIDR. 실습 시 본인 IP/32로 좁히는 것을 권장"
  type        = list(string)
  default     = ["0.0.0.0/0"]
}
