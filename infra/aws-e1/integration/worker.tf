resource "aws_ecs_cluster" "worker" {
  for_each = local.instances
  name     = local.prefix
  setting {
    name  = "containerInsights"
    value = "disabled"
  }
}

resource "aws_cloudwatch_log_group" "worker" {
  for_each          = local.instances
  name              = "/ecs/${local.prefix}/worker"
  retention_in_days = 7
}

resource "aws_iam_role" "execution" {
  for_each = local.instances
  name     = "${local.prefix}-worker-execution"
  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect    = "Allow"
      Principal = { Service = "ecs-tasks.amazonaws.com" }
      Action    = "sts:AssumeRole"
      Condition = {
        StringEquals = { "aws:SourceAccount" = each.value.account_id }
        ArnLike      = { "aws:SourceArn" = "${local.wiring[each.key].ecs}:*" }
      }
    }]
  })
}

resource "aws_iam_role_policy" "pull" {
  for_each = local.instances
  role     = aws_iam_role.execution[each.key].id
  name     = "rc8-pull-and-logs"
  policy = jsonencode({
    Version = "2012-10-17"
    Statement = [
      { Effect = "Allow", Action = ["ecr:GetAuthorizationToken"], Resource = "*" },
      {
        Effect   = "Allow"
        Action   = ["ecr:BatchGetImage", "ecr:GetDownloadUrlForLayer", "ecr:BatchCheckLayerAvailability"]
        Resource = "arn:aws:ecr:${local.region}:${each.value.account_id}:repository/${local.repo}"
      },
      {
        Effect   = "Allow"
        Action   = ["logs:CreateLogStream", "logs:PutLogEvents"]
        Resource = "arn:aws:logs:${local.region}:${each.value.account_id}:log-group:${aws_cloudwatch_log_group.worker[each.key].name}:log-stream:rc8/worker/*"
      }
    ]
  })
}

locals {
  containers = { for k, v in local.instances : k => {
    image                  = local.wiring[k].image
    readonlyRootFilesystem = true
    # ECS returns an explicit empty add list. Match it to avoid replacing revision 1.
    linuxParameters = { capabilities = { add = [], drop = ["ALL"] } }

    logConfiguration = {
      logDriver = "awslogs"
      options = {
        "awslogs-region"        = local.region
        "awslogs-group"         = aws_cloudwatch_log_group.worker[k].name
        "awslogs-stream-prefix" = "rc8"
      }
    }
  } }
}

resource "aws_ecs_task_definition" "worker" {
  for_each                 = local.instances
  family                   = "${local.prefix}-queue-worker"
  requires_compatibilities = ["FARGATE"]
  network_mode             = "awsvpc"
  cpu                      = "2048"
  memory                   = "4096"
  execution_role_arn       = aws_iam_role.execution[each.key].arn
  task_role_arn            = local.wiring[each.key].task_role
  runtime_platform {
    operating_system_family = "LINUX"
    cpu_architecture        = "ARM64"
  }
  container_definitions = jsonencode([
    merge(local.containers[each.key], {
      name       = "worker"
      essential  = true
      user       = "10001:10001"
      privileged = false
      entryPoint = ["/usr/local/bin/python", "-I", "-S", "-B", "-c", file("${path.module}/guard.py")]
      command    = ["rc8-worker"]
      environment = [for name, value in {
        EXPECTED_ACCOUNT_ID       = each.value.account_id
        JOBS_TABLE                = "${local.prefix}-jobs"
        QUEUE_URL                 = local.wiring[each.key].queue
        MAX_MESSAGES              = "1"
        AWS_EC2_METADATA_DISABLED = "true"
      } : { name = name, value = value }]
    })
  ])
  depends_on = [aws_iam_role_policy.pull]
}
