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

# --- Module 13: Multi-region ------------------------------------------------
variable "create_ecr_repositories" {
  description = "false 이면 ECR 리포지토리를 만들지 않고 (복제된) 기존 리포지토리 URL 만 계산한다 (DR 리전용)"
  type        = bool
  default     = true
}

variable "ecr_repo_prefix" {
  description = "ECR 리포지토리 prefix. null 이면 name 사용. DR 리전에서는 primary 의 name 으로 지정"
  type        = string
  default     = null
}

variable "ecr_replication_region" {
  description = "이미지를 복제할 대상 리전 (빈 문자열이면 복제하지 않음)"
  type        = string
  default     = ""
}
