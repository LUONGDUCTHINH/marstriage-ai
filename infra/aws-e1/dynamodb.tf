resource "aws_dynamodb_table" "human_reviews" {
  name         = "${local.name_prefix}-reviews"
  billing_mode = "PAY_PER_REQUEST"

  hash_key  = "job_id"
  range_key = "entry"

  attribute {
    name = "job_id"
    type = "S"
  }

  attribute {
    name = "entry"
    type = "S"
  }

  attribute {
    name = "review_owner"
    type = "S"
  }

  global_secondary_index {
    name = "review-owner-index"
    key_schema {
      attribute_name = "review_owner"
      key_type       = "HASH"
    }

    key_schema {
      attribute_name = "job_id"
      key_type       = "RANGE"
    }
    projection_type = "KEYS_ONLY"
  }

  point_in_time_recovery {
    enabled = true
  }

  server_side_encryption {
    enabled = true
  }

  deletion_protection_enabled = true

  lifecycle {
    prevent_destroy = true
  }

  tags = {
    Component = "HumanReview"
    Name      = "${local.name_prefix}-reviews"
  }
}
