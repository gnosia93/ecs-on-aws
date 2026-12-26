locals {
  repositories = ["api", "inventory", "worker", "log-router", "fat-api"]

  # DR 리전(Module 13)에서는 리포지토리를 만들지 않고 primary 의 ECR 복제본을 사용한다.
  ecr_prefix = coalesce(var.ecr_repo_prefix, var.name)
  registry   = "${data.aws_caller_identity.current.account_id}.dkr.ecr.${var.region}.amazonaws.com"
  ecr_urls = var.create_ecr_repositories ? {
    for k, v in aws_ecr_repository.this : k => v.repository_url
    } : {
    for r in local.repositories : r => "${local.registry}/${local.ecr_prefix}/${r}"
  }
}

resource "aws_ecr_repository" "this" {
  for_each             = var.create_ecr_repositories ? toset(local.repositories) : toset([])
  name                 = "${local.ecr_prefix}/${each.value}"
  image_tag_mutability = "MUTABLE" # 프로덕션에서는 IMMUTABLE + digest pinning 권장 (Lab 7 참고)
  force_delete         = true

  image_scanning_configuration {
    scan_on_push = true
  }
}

resource "aws_ecr_lifecycle_policy" "this" {
  for_each   = aws_ecr_repository.this
  repository = each.value.name

  policy = jsonencode({
    rules = [{
      rulePriority = 1
      description  = "keep last 20 images"
      selection = {
        tagStatus   = "any"
        countType   = "imageCountMoreThan"
        countNumber = 20
      }
      action = { type = "expire" }
    }]
  })
}

# ---------------------------------------------------------------------------
# Pull-through cache (Module 9 / 11)
#   <registry>/ecr-public/<upstream path>  ->  public.ecr.aws/<upstream path>
#   첫 pull 때 ECR 이 upstream 에서 가져와 private 리포지토리로 캐시한다.
#   -> NAT 없이 VPC Endpoint 만으로 public 이미지 사용 가능, Docker Hub rate limit 회피
# ---------------------------------------------------------------------------
resource "aws_ecr_pull_through_cache_rule" "ecr_public" {
  count                 = var.create_ecr_repositories ? 1 : 0
  ecr_repository_prefix = "ecr-public"
  upstream_registry_url = "public.ecr.aws"
}

# ---------------------------------------------------------------------------
# Cross-region replication (Module 13)
#   설정 이후에 push 된 이미지부터 복제된다. 대상 리전에 리포지토리가 없으면 자동 생성된다.
# ---------------------------------------------------------------------------
resource "aws_ecr_replication_configuration" "this" {
  count = var.ecr_replication_region != "" && var.create_ecr_repositories ? 1 : 0

  replication_configuration {
    rule {
      destination {
        region      = var.ecr_replication_region
        registry_id = data.aws_caller_identity.current.account_id
      }

      repository_filter {
        filter      = "${local.ecr_prefix}/"
        filter_type = "PREFIX_MATCH"
      }
    }
  }
}
