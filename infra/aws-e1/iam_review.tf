resource "aws_iam_role" "review_api" {
  name = "${local.name_prefix}-review-api"

  assume_role_policy = jsonencode({
    Version = "2012-10-17"
    Statement = [{
      Effect = "Allow"
      Principal = {
        Service = "lambda.amazonaws.com"
      }
      Action = "sts:AssumeRole"
    }]
  })

  tags = {
    Component = "HumanReviewAPI"
  }
}

resource "aws_iam_role_policy" "review_dynamodb" {
  name = "${local.name_prefix}-review-dynamodb"
  role = aws_iam_role.review_api.id

  policy = jsonencode({
    Version = "2012-10-17"

    Statement = [
      {
        Sid    = "ReviewStateAndAudit"
        Effect = "Allow"

        Action = [
          "dynamodb:GetItem",
          "dynamodb:PutItem",
          "dynamodb:Query"
        ]

        Resource = aws_dynamodb_table.human_reviews.arn
      },
      {
        Sid      = "OwnerReviewQueue"
        Effect   = "Allow"
        Action   = ["dynamodb:Query"]
        Resource = "${aws_dynamodb_table.human_reviews.arn}/index/review-owner-index"
      }
    ]
  })
}
