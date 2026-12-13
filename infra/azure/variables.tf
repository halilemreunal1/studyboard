variable "project_name" {
  description = "Project prefix for Azure resources"
  type        = string
  default     = "studyboard"
}

variable "azure_subscription_id" {
  description = "Azure subscription ID"
  type        = string
  default     = "d9d78034-fe37-4257-9d4b-6349c2b21dbc"
}

variable "location" {
  description = "Azure region for Resource Group, Key Vault, and Container Apps (Sweden Central, co-located with AWS eu-north-1)"
  type        = string
  default     = "swedencentral"
}

variable "swa_location" {
  description = "Azure region for Static Web Apps Free (globally CDN-distributed)"
  type        = string
  default     = "eastus2"
}

variable "backend_image" {
  description = "Container image URL on ghcr.io for the FastAPI backend"
  type        = string
  default     = "ghcr.io/halilemreunal1/studyboard/backend:latest"
}

variable "aws_region" {
  description = "AWS region where S3 and DynamoDB reside"
  type        = string
  default     = "eu-north-1"
}

variable "s3_bucket_name" {
  description = "AWS S3 bucket name from infra/aws output"
  type        = string
  default     = "studyboard-notes-258506449836"
}

variable "dynamodb_table_name" {
  description = "AWS DynamoDB table name from infra/aws output"
  type        = string
  default     = "studyboard-items"
}

variable "aws_access_key_id" {
  description = "Least-privilege AWS Access Key ID stored in Key Vault"
  type        = string
  sensitive   = true
  default     = "PLACEHOLDER_FOR_PR_PLAN"
}

variable "aws_secret_access_key" {
  description = "Least-privilege AWS Secret Access Key stored in Key Vault"
  type        = string
  sensitive   = true
  default     = "PLACEHOLDER_FOR_PR_PLAN"
}
