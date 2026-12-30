output "api_lambda_name" {
  value = aws_lambda_function.api.function_name
}

output "api_lambda_arn" {
  value = aws_lambda_function.api.arn
}

output "api_lambda_invoke_arn" {
  value = aws_lambda_function.api.invoke_arn
}

output "dispatcher_lambda_name" {
  value = aws_lambda_function.dispatcher.function_name
}

output "dispatcher_lambda_arn" {
  value = aws_lambda_function.dispatcher.arn
}

output "api_log_group_name" {
  value = aws_cloudwatch_log_group.api.name
}

output "dispatcher_log_group_name" {
  value = aws_cloudwatch_log_group.dispatcher.name
}
