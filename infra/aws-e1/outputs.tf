output "review_table_name" {
  value = aws_dynamodb_table.human_reviews.name
}

output "review_table_arn" {
  value = aws_dynamodb_table.human_reviews.arn
}

output "review_owner_index_arn" {
  value = "${aws_dynamodb_table.human_reviews.arn}/index/review-owner-index"
}
