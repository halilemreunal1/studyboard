output "s3_bucket_name" {
  description = "Private S3 bucket name for study notes"
  value       = aws_s3_bucket.notes.id
}

output "dynamodb_table_name" {
  description = "DynamoDB table name for study items"
  value       = aws_dynamodb_table.items.name
}

output "lambda_function_name" {
  description = "Lambda function name triggered by S3 uploads"
  value       = aws_lambda_function.file_processor.function_name
}

output "backend_aws_access_key_id" {
  description = "Least-privilege AWS Access Key ID for Azure backend (stored in Key Vault)"
  value       = aws_iam_access_key.backend.id
  sensitive   = true
}

output "backend_aws_secret_access_key" {
  description = "Least-privilege AWS Secret Access Key for Azure backend (stored in Key Vault)"
  value       = aws_iam_access_key.backend.secret
  sensitive   = true
}
