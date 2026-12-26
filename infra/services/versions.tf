terraform {
  required_version = ">= 1.6"

  required_providers {
    aws = {
      source  = "hashicorp/aws"
      version = ">= 6.14, < 7.0"
    }
    random = {
      source  = "hashicorp/random"
      version = ">= 3.6"
    }
    archive = {
      source  = "hashicorp/archive"
      version = ">= 2.4"
    }
  }
}

# workspace 별로 같은 이름의 foundation workspace state 를 읽는다 (Module 13: dr)
data "terraform_remote_state" "foundation" {
  backend = "local"
  config = {
    path = terraform.workspace == "default" ? "${path.module}/../foundation/terraform.tfstate" : "${path.module}/../foundation/terraform.tfstate.d/${terraform.workspace}/terraform.tfstate"
  }
}

locals {
  f       = data.terraform_remote_state.foundation.outputs
  name    = local.f.name
  region  = local.f.region
  account = local.f.account_id
}

provider "aws" {
  region = local.region

  default_tags {
    tags = {
      Project   = local.name
      ManagedBy = "terraform"
      Workshop  = "ecs-on-aws"
    }
  }
}
