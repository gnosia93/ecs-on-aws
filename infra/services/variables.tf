# ---------------------------------------------------------------------------
# 각 Lab은 이 변수들을 terraform.tfvars 에서 바꿔가며 진행한다.
# ---------------------------------------------------------------------------

variable "image_tag" {
  description = "api/inventory/worker 이미지 태그 (scripts/build-push.sh 로 push한 태그)"
  type        = string
  default     = "v1"
}

variable "api_image_tag" {
  description = "api 이미지 태그만 별도로 지정 (null이면 image_tag 사용). Blue/Green 실습용"
  type        = string
  default     = null
}

# --- Lab 3: Capacity -------------------------------------------------------
variable "api_capacity" {
  description = "fargate | fargate_spot_mix | ec2"
  type        = string
  default     = "fargate"

  validation {
    condition     = contains(["fargate", "fargate_spot_mix", "ec2"], var.api_capacity)
    error_message = "api_capacity는 fargate, fargate_spot_mix, ec2 중 하나."
  }
}

variable "api_placement" {
  description = "EC2 capacity 사용 시 placement 전략: spread_az | binpack"
  type        = string
  default     = "spread_az"
}

variable "api_desired_count" {
  type    = number
  default = 2
}

# --- Lab 4: Auto Scaling ---------------------------------------------------
variable "enable_autoscaling" {
  type    = bool
  default = false
}

variable "worker_backlog_target" {
  description = "태스크당 허용 backlog(메시지 수) = 허용 지연시간 / 메시지당 처리시간"
  type        = number
  default     = 10
}

variable "worker_process_seconds" {
  description = "worker가 메시지 1건 처리에 소요하는 시간 (시뮬레이션)"
  type        = number
  default     = 1
}

# --- Lab 5: Observability --------------------------------------------------
variable "enable_firelens" {
  type    = bool
  default = false
}

# --- Lab 6: Deployments ----------------------------------------------------
variable "api_deployment_strategy" {
  description = "ROLLING | BLUE_GREEN"
  type        = string
  default     = "ROLLING"

  validation {
    condition     = contains(["ROLLING", "BLUE_GREEN"], var.api_deployment_strategy)
    error_message = "ROLLING 또는 BLUE_GREEN."
  }
}

variable "bake_time_minutes" {
  type    = number
  default = 3
}

variable "enable_bg_lifecycle_hook" {
  type    = bool
  default = true
}

variable "enable_alarm_rollback" {
  type    = bool
  default = false
}

variable "api_fail_rate" {
  description = "api /products 응답 중 5xx 비율 (0.0 ~ 1.0). 배포 실패 시뮬레이션"
  type        = number
  default     = 0
}

# --- Lab 7: Security -------------------------------------------------------
variable "enable_hardening" {
  description = "readonlyRootFilesystem + capability drop + non-root 등 컨테이너 하드닝"
  type        = bool
  default     = false
}
