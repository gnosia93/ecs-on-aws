# ---------------------------------------------------------------------------
# EC2 Capacity Provider (Cluster Auto Scaling)
#  - ASG desired capacity는 ECS가 CapacityProviderReservation 메트릭 기반으로 관리
#  - managed termination protection: 태스크가 실행 중인 인스턴스는 scale-in 보호
#  - managed draining: 인스턴스 종료 시 태스크를 DRAINING 후 다른 인스턴스로 재배치
# ---------------------------------------------------------------------------
locals {
  ami_ssm_param = var.cpu_architecture == "ARM64" ? "/aws/service/ecs/optimized-ami/amazon-linux-2023/arm64/recommended/image_id" : "/aws/service/ecs/optimized-ami/amazon-linux-2023/recommended/image_id"
}

data "aws_ssm_parameter" "ecs_ami" {
  name = local.ami_ssm_param
}

data "aws_iam_policy_document" "ec2_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ec2.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "ecs_instance" {
  name               = "${var.name}-ecs-instance"
  assume_role_policy = data.aws_iam_policy_document.ec2_assume.json
}

resource "aws_iam_role_policy_attachment" "ecs_instance" {
  for_each = toset([
    "arn:${data.aws_partition.current.partition}:iam::aws:policy/service-role/AmazonEC2ContainerServiceforEC2Role",
    "arn:${data.aws_partition.current.partition}:iam::aws:policy/AmazonSSMManagedInstanceCore",
  ])
  role       = aws_iam_role.ecs_instance.name
  policy_arn = each.value
}

resource "aws_iam_instance_profile" "ecs_instance" {
  name = "${var.name}-ecs-instance"
  role = aws_iam_role.ecs_instance.name
}

resource "aws_security_group" "ecs_instance" {
  name        = "${var.name}-ecs-instance"
  description = "ECS container instances (primary ENI only; tasks use their own ENIs in awsvpc)"
  vpc_id      = aws_vpc.this.id

  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
}

resource "aws_launch_template" "ecs" {
  name_prefix   = "${var.name}-ecs-"
  image_id      = data.aws_ssm_parameter.ecs_ami.value
  instance_type = var.ec2_instance_type

  iam_instance_profile {
    arn = aws_iam_instance_profile.ecs_instance.arn
  }

  vpc_security_group_ids = [aws_security_group.ecs_instance.id]

  # IMDSv2 강제 + hop limit 1: bridge 모드 컨테이너에서 인스턴스 자격증명 탈취 방지
  metadata_options {
    http_endpoint               = "enabled"
    http_tokens                 = "required"
    http_put_response_hop_limit = 1
  }

  monitoring {
    enabled = true
  }

  user_data = base64encode(<<-EOT
    #!/bin/bash
    cat >> /etc/ecs/ecs.config <<'CFG'
    ECS_CLUSTER=${var.name}
    ECS_CONTAINER_STOP_TIMEOUT=120s
    ECS_ENABLE_SPOT_INSTANCE_DRAINING=true
    ECS_AWSVPC_BLOCK_IMDS=true
    ECS_ENABLE_CONTAINER_METADATA=true
    ECS_IMAGE_PULL_BEHAVIOR=prefer-cached
    CFG
  EOT
  )

  tag_specifications {
    resource_type = "instance"
    tags          = { Name = "${var.name}-ecs-instance" }
  }
}

resource "aws_autoscaling_group" "ecs" {
  name_prefix         = "${var.name}-ecs-"
  vpc_zone_identifier = aws_subnet.private[*].id
  min_size            = 0
  max_size            = var.ec2_max_size
  desired_capacity    = 0

  # managed termination protection을 쓰려면 ASG 레벨 scale-in protection이 필요
  protect_from_scale_in = true

  # 워크샵 정리(destroy) 시 scale-in 보호된 인스턴스가 있어도 삭제되도록
  force_delete = true

  launch_template {
    id      = aws_launch_template.ecs.id
    version = "$Latest"
  }

  tag {
    key                 = "AmazonECSManaged"
    value               = "true"
    propagate_at_launch = true
  }

  lifecycle {
    # desired capacity는 ECS Cluster Auto Scaling이 관리한다
    ignore_changes = [desired_capacity]
  }
}

resource "aws_ecs_capacity_provider" "ec2" {
  # Capacity Provider 이름은 "aws", "ecs", "fargate" 로 시작할 수 없다
  name = "cp-${var.name}-ec2"

  auto_scaling_group_provider {
    auto_scaling_group_arn         = aws_autoscaling_group.ecs.arn
    managed_termination_protection = "ENABLED"
    managed_draining               = "ENABLED"

    managed_scaling {
      status                    = "ENABLED"
      target_capacity           = 100 # 100 = 여유 인스턴스 없이 꽉 채움. <100 이면 headroom 확보
      minimum_scaling_step_size = 1
      maximum_scaling_step_size = 4
      instance_warmup_period    = 120
    }
  }
}
