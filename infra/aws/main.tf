# AWS side of the incentive engine: the event stream (MSK), the lake bucket the Spark job reads and writes,
# and the Go scorer on ECS Fargate behind an internal load balancer. Validated in CI with `terraform validate`;
# never applied from this repository.

terraform {
  required_version = ">= 1.6"
  required_providers {
    aws = { source = "hashicorp/aws", version = "~> 5.60" }
  }
}

provider "aws" {
  region = var.region
}

locals {
  name = "sie-${var.env}"
  tags = { project = "subscriber-incentive-engine", env = var.env, owner = "growth-ml" }
}

resource "aws_s3_bucket" "lake" {
  bucket = "${local.name}-lake"
  tags   = local.tags
}

resource "aws_s3_bucket_public_access_block" "lake" {
  bucket                  = aws_s3_bucket.lake.id
  block_public_acls       = true
  block_public_policy     = true
  ignore_public_acls      = true
  restrict_public_buckets = true
}

resource "aws_s3_bucket_server_side_encryption_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id
  rule {
    apply_server_side_encryption_by_default { sse_algorithm = "aws:kms" }
  }
}

resource "aws_s3_bucket_lifecycle_configuration" "lake" {
  bucket = aws_s3_bucket.lake.id
  rule {
    id     = "expire-raw-events"
    status = "Enabled"
    filter { prefix = "raw/events/" }
    expiration { days = var.raw_event_retention_days }
  }
}

resource "aws_security_group" "msk" {
  name   = "${local.name}-msk"
  vpc_id = var.vpc_id
  ingress {
    from_port       = 9098
    to_port         = 9098
    protocol        = "tcp"
    security_groups = [aws_security_group.scorer.id]
    description     = "IAM-authenticated Kafka from the scorer and the Databricks workers"
  }
  tags = local.tags
}

resource "aws_msk_serverless_cluster" "events" {
  cluster_name = "${local.name}-events"
  vpc_config {
    subnet_ids         = var.private_subnet_ids
    security_group_ids = [aws_security_group.msk.id]
  }
  client_authentication {
    sasl {
      iam { enabled = true }
    }
  }
  tags = local.tags
}

resource "aws_ecs_cluster" "serving" {
  name = "${local.name}-serving"
  setting {
    name  = "containerInsights"
    value = "enabled"
  }
  tags = local.tags
}

resource "aws_cloudwatch_log_group" "scorer" {
  name              = "/ecs/${local.name}-scorer"
  retention_in_days = 30
  tags              = local.tags
}

data "aws_iam_policy_document" "ecs_assume" {
  statement {
    actions = ["sts:AssumeRole"]
    principals {
      type        = "Service"
      identifiers = ["ecs-tasks.amazonaws.com"]
    }
  }
}

resource "aws_iam_role" "execution" {
  name               = "${local.name}-scorer-exec"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
  tags               = local.tags
}

resource "aws_iam_role_policy_attachment" "execution" {
  role       = aws_iam_role.execution.name
  policy_arn = "arn:aws:iam::aws:policy/service-role/AmazonECSTaskExecutionRolePolicy"
}

resource "aws_iam_role" "task" {
  name               = "${local.name}-scorer-task"
  assume_role_policy = data.aws_iam_policy_document.ecs_assume.json
  tags               = local.tags
}

data "aws_iam_policy_document" "task" {
  statement {
    sid       = "ReadPromotedBundle"
    actions   = ["s3:GetObject"]
    resources = ["${aws_s3_bucket.lake.arn}/models/promoted/*"]
  }
  statement {
    sid       = "WriteDecisionLog"
    actions   = ["kafka-cluster:Connect", "kafka-cluster:WriteData", "kafka-cluster:DescribeTopic"]
    resources = [aws_msk_serverless_cluster.events.arn, "${replace(aws_msk_serverless_cluster.events.arn, ":cluster/", ":topic/")}/*"]
  }
}

resource "aws_iam_role_policy" "task" {
  role   = aws_iam_role.task.id
  policy = data.aws_iam_policy_document.task.json
}

resource "aws_security_group" "scorer" {
  name   = "${local.name}-scorer"
  vpc_id = var.vpc_id
  ingress {
    from_port   = 8080
    to_port     = 8080
    protocol    = "tcp"
    cidr_blocks = var.internal_cidrs
    description = "Internal callers only (CRM orchestration)"
  }
  egress {
    from_port   = 0
    to_port     = 0
    protocol    = "-1"
    cidr_blocks = ["0.0.0.0/0"]
  }
  tags = local.tags
}

resource "aws_ecs_task_definition" "scorer" {
  family                   = "${local.name}-scorer"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = 512
  memory                   = 1024
  execution_role_arn       = aws_iam_role.execution.arn
  task_role_arn            = aws_iam_role.task.arn
  container_definitions = jsonencode([{
    name         = "scorer"
    image        = var.scorer_image
    essential    = true
    portMappings = [{ containerPort = 8080, protocol = "tcp" }]
    command      = ["-bundle", "/model/bundle.json.gz", "-addr", ":8080"]
    healthCheck  = { command = ["CMD", "/scorer", "-healthcheck"], interval = 15, retries = 3, timeout = 3 }
    logConfiguration = {
      logDriver = "awslogs"
      options = {
        awslogs-group         = aws_cloudwatch_log_group.scorer.name
        awslogs-region        = var.region
        awslogs-stream-prefix = "scorer"
      }
    }
  }])
  tags = local.tags
}

resource "aws_ecs_service" "scorer" {
  name            = "${local.name}-scorer"
  cluster         = aws_ecs_cluster.serving.id
  task_definition = aws_ecs_task_definition.scorer.arn
  desired_count   = var.scorer_tasks
  launch_type     = "FARGATE"
  network_configuration {
    subnets         = var.private_subnet_ids
    security_groups = [aws_security_group.scorer.id]
  }
  deployment_circuit_breaker {
    enable   = true
    rollback = true
  }
  tags = local.tags
}
