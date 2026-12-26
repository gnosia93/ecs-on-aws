locals {
  cluster_name = local.f.cluster_name
  cluster_arn  = local.f.cluster_arn
  ecr          = local.f.ecr_repository_urls
  arch         = local.f.cpu_architecture

  api_image       = "${local.ecr["api"]}:${coalesce(var.api_image_tag, var.image_tag)}"
  inventory_image = "${local.ecr["inventory"]}:${var.image_tag}"
  worker_image    = "${local.ecr["worker"]}:${var.image_tag}"
  router_image    = "${local.ecr["log-router"]}:${var.image_tag}"

  is_bg = var.api_deployment_strategy == "BLUE_GREEN"

  capacity_strategies = {
    fargate = [
      { capacity_provider = "FARGATE", base = 0, weight = 1 },
    ]
    # base 2개는 On-Demand로 보장, 나머지는 Spot:OnDemand = 3:1
    fargate_spot_mix = [
      { capacity_provider = "FARGATE", base = 2, weight = 1 },
      { capacity_provider = "FARGATE_SPOT", base = 0, weight = 3 },
    ]
    ec2 = [
      { capacity_provider = local.f.ec2_capacity_provider, base = 0, weight = 1 },
    ]
  }

  placement_strategies = {
    spread_az = [
      { type = "spread", field = "attribute:ecs.availability-zone" },
      { type = "spread", field = "instanceId" },
    ]
    binpack = [
      { type = "binpack", field = "memory" },
    ]
  }
}
