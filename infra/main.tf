locals {
  name = var.project

  routes = [
    "POST /events",
    "POST /demo",
    "GET /events/{id}",
    "GET /events/{id}/status",
    "PUT /events/{id}/tables",
    "POST /events/{id}/guests",
    "DELETE /events/{id}/guests/{gid}",
    "POST /events/{id}/constraints",
    "DELETE /events/{id}/constraints/{cid}",
    "POST /events/{id}/solve",
    "POST /events/{id}/resolve",
  ]
  solve_routes = ["POST /events/{id}/solve", "POST /events/{id}/resolve"]

  # workflow steps (the HTTP api function is separate: it needs the state machine ARN)
  functions = {
    load    = { handler = "workflow.step_load", memory = 512, timeout = 10 }
    solve   = { handler = "workflow.step_solve", memory = 1769, timeout = 10 }
    resolve = { handler = "workflow.step_resolve", memory = 1769, timeout = 10 }
    save    = { handler = "workflow.step_save", memory = 256, timeout = 10 }
  }
}

# ---------------------------------------------------------------- storage
resource "aws_dynamodb_table" "main" {
  name         = local.name
  billing_mode = "PAY_PER_REQUEST"
  hash_key     = "PK"
  range_key    = "SK"

  attribute {
    name = "PK"
    type = "S"
  }
  attribute {
    name = "SK"
    type = "S"
  }

  ttl {
    attribute_name = "ttl"
    enabled        = true
  }
}

# ---------------------------------------------------------------- lambdas
# Run backend/build.sh first; it stages handlers + solver into backend/dist.
data "archive_file" "lambda" {
  type        = "zip"
  source_dir  = "${path.module}/../backend/dist"
  output_path = "${path.module}/.build/lambda.zip"
}

resource "aws_cloudwatch_log_group" "fn" {
  for_each          = local.functions
  name              = "/aws/lambda/${local.name}-${each.key}"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "fn" {
  for_each         = local.functions
  function_name    = "${local.name}-${each.key}"
  role             = aws_iam_role.wf.arn
  runtime          = "python3.12"
  architectures    = ["arm64"]
  handler          = each.value.handler
  memory_size      = each.value.memory
  timeout          = each.value.timeout
  filename         = data.archive_file.lambda.output_path
  source_code_hash = data.archive_file.lambda.output_base64sha256

  environment {
    variables = { TABLE_NAME = aws_dynamodb_table.main.name, SOLVER_TIME_LIMIT = var.solver_time_limit }
  }

  depends_on = [aws_cloudwatch_log_group.fn]
}

resource "aws_cloudwatch_log_group" "api_fn" {
  name              = "/aws/lambda/${local.name}-api"
  retention_in_days = var.log_retention_days
}

resource "aws_lambda_function" "api" {
  function_name    = "${local.name}-api"
  role             = aws_iam_role.api.arn
  runtime          = "python3.12"
  architectures    = ["arm64"]
  handler          = "api.handler"
  memory_size      = 512
  timeout          = 15
  filename         = data.archive_file.lambda.output_path
  source_code_hash = data.archive_file.lambda.output_base64sha256

  environment {
    variables = { TABLE_NAME = aws_dynamodb_table.main.name, STATE_MACHINE_ARN = aws_sfn_state_machine.plan.arn }
  }

  depends_on = [aws_cloudwatch_log_group.api_fn]
}

# ---------------------------------------------------------------- workflow
resource "aws_cloudwatch_log_group" "sfn" {
  name              = "/aws/vendedlogs/states/${local.name}"
  retention_in_days = var.log_retention_days
}

resource "aws_sfn_state_machine" "plan" {
  name     = "${local.name}-plan"
  type     = "EXPRESS"
  role_arn = aws_iam_role.sfn.arn

  definition = templatefile("${path.module}/state_machine.json.tftpl", {
    load_arn    = aws_lambda_function.fn["load"].arn
    solve_arn   = aws_lambda_function.fn["solve"].arn
    resolve_arn = aws_lambda_function.fn["resolve"].arn
    save_arn    = aws_lambda_function.fn["save"].arn
  })

  logging_configuration {
    log_destination        = "${aws_cloudwatch_log_group.sfn.arn}:*"
    include_execution_data = false # payloads hold guest names
    level                  = "ERROR"
  }
}

# ---------------------------------------------------------------- http api
resource "aws_apigatewayv2_api" "http" {
  name          = local.name
  protocol_type = "HTTP"

  cors_configuration {
    allow_origins = concat(["https://main.${aws_amplify_app.web.default_domain}"], var.extra_origins)
    allow_methods = ["GET", "POST", "PUT", "DELETE", "OPTIONS"]
    allow_headers = ["content-type"]
    max_age       = 3600
  }
}

resource "aws_apigatewayv2_integration" "api" {
  api_id                 = aws_apigatewayv2_api.http.id
  integration_type       = "AWS_PROXY"
  integration_uri        = aws_lambda_function.api.invoke_arn
  payload_format_version = "2.0"
}

resource "aws_apigatewayv2_route" "r" {
  for_each  = toset(local.routes)
  api_id    = aws_apigatewayv2_api.http.id
  route_key = each.value
  target    = "integrations/${aws_apigatewayv2_integration.api.id}"
}

resource "aws_cloudwatch_log_group" "access" {
  name              = "/aws/apigateway/${local.name}"
  retention_in_days = var.log_retention_days
}

resource "aws_apigatewayv2_stage" "default" {
  api_id      = aws_apigatewayv2_api.http.id
  name        = "$default"
  auto_deploy = true

  default_route_settings {
    throttling_rate_limit  = var.throttle_rate
    throttling_burst_limit = var.throttle_rate * 2
  }

  dynamic "route_settings" {
    for_each = toset(local.solve_routes)
    content {
      route_key              = route_settings.value
      throttling_rate_limit  = var.solve_throttle_rate
      throttling_burst_limit = var.solve_throttle_rate * 2
    }
  }

  access_log_settings {
    destination_arn = aws_cloudwatch_log_group.access.arn
    format = jsonencode({
      id = "$context.requestId", time = "$context.requestTime", route = "$context.routeKey", status = "$context.status",
      ms = "$context.responseLatency", ip = "$context.identity.sourceIp", err = "$context.error.message"
    })
  }

  depends_on = [aws_apigatewayv2_route.r]
}

resource "aws_lambda_permission" "api" {
  statement_id  = "AllowHttpApi"
  action        = "lambda:InvokeFunction"
  function_name = aws_lambda_function.api.function_name
  principal     = "apigateway.amazonaws.com"
  source_arn    = "${aws_apigatewayv2_api.http.execution_arn}/*/*"
}

# ---------------------------------------------------------------- frontend hosting
# Content is pushed with frontend/deploy.sh (manual zip deploy, no Git needed).
resource "aws_amplify_app" "web" {
  name     = local.name
  platform = "WEB"

  custom_rule {
    source = "</^[^.]+$|\\.(?!(css|gif|ico|jpg|js|png|txt|svg|woff|woff2|ttf|map|json|webp)$)([^.]+$)/>"
    target = "/index.html"
    status = "200"
  }
}

resource "aws_amplify_branch" "main" {
  app_id      = aws_amplify_app.web.id
  branch_name = "main"
  stage       = "PRODUCTION"
}

# ---------------------------------------------------------------- keep warm
# A ping every 5 minutes keeps one container of each function alive, so the first request after a quiet
# spell skips the cold start (Python + boto3 init, four functions in a row). Roughly 43k tiny invocations a month.
locals {
  warm_functions = toset(concat(keys(local.functions), ["api"]))
}

resource "aws_cloudwatch_event_rule" "warm" {
  name                = "${local.name}-warm"
  schedule_expression = "rate(5 minutes)"
}

resource "aws_cloudwatch_event_target" "warm" {
  for_each = local.warm_functions
  rule     = aws_cloudwatch_event_rule.warm.name
  arn      = each.key == "api" ? aws_lambda_function.api.arn : aws_lambda_function.fn[each.key].arn
  input    = jsonencode({ warmup = true })
}

resource "aws_lambda_permission" "warm" {
  for_each      = local.warm_functions
  statement_id  = "AllowWarmSchedule"
  action        = "lambda:InvokeFunction"
  function_name = each.key == "api" ? aws_lambda_function.api.function_name : aws_lambda_function.fn[each.key].function_name
  principal     = "events.amazonaws.com"
  source_arn    = aws_cloudwatch_event_rule.warm.arn
}
