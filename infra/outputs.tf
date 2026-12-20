output "api_url" {
  value = aws_apigatewayv2_stage.default.invoke_url
}

output "site_url" {
  value = "https://main.${aws_amplify_app.web.default_domain}"
}

output "amplify_app_id" {
  value = aws_amplify_app.web.id
}

output "table_name" {
  value = aws_dynamodb_table.main.name
}

output "state_machine_arn" {
  value = aws_sfn_state_machine.plan.arn
}
