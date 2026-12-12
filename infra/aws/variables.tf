variable "aws_region" {
  description = "AWS region for StudyBoard resources"
  type        = string
  default     = "eu-north-1"
}

variable "project_name" {
  description = "Project prefix for all AWS resource names"
  type        = string
  default     = "studyboard"
}

variable "allowed_cors_origins" {
  description = "Browser origins allowed to upload/download via S3 presigned URLs"
  type        = list(string)
  default = [
    "http://localhost:5173",
    "https://*.azurestaticapps.net"
  ]
}
