data "azurerm_client_config" "current" {}

resource "random_string" "kv_suffix" {
  length  = 6
  special = false
  upper   = false
}

resource "random_uuid" "api_scope" {}

# --- Resource Group ---
resource "azurerm_resource_group" "main" {
  name     = "rg-${var.project_name}"
  location = var.location

  tags = {
    Project   = var.project_name
    ManagedBy = "terraform"
  }
}

# --- Azure Static Web App (Free Tier) ---
resource "azurerm_static_web_app" "frontend" {
  name                = "swa-${var.project_name}"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
  sku_tier            = "Free"
  sku_size            = "Free"

  tags = {
    Project   = var.project_name
    ManagedBy = "terraform"
  }
}

# --- Microsoft Entra ID App Registration (MSAL SPA + Backend JWT Audience) ---
resource "azuread_application" "studyboard" {
  display_name     = "StudyBoard Web App"
  sign_in_audience = "AzureADandPersonalMicrosoftAccount"

  single_page_application {
    redirect_uris = [
      "http://localhost:5173",
      "https://${azurerm_static_web_app.frontend.default_host_name}"
    ]
  }

  api {
    requested_access_token_version = 2

    oauth2_permission_scope {
      admin_consent_description  = "Allow StudyBoard web app to call StudyBoard API on behalf of the signed-in user"
      admin_consent_display_name = "Access StudyBoard API"
      enabled                    = true
      id                         = random_uuid.api_scope.result
      type                       = "User"
      user_consent_description   = "Allow StudyBoard web app to manage your study items and notes"
      user_consent_display_name  = "Access StudyBoard API"
      value                      = "access_as_user"
    }
  }
}

resource "azuread_application_identifier_uri" "studyboard" {
  application_id = azuread_application.studyboard.id
  identifier_uri = "api://${azuread_application.studyboard.client_id}"
}

resource "azuread_service_principal" "studyboard" {
  client_id = azuread_application.studyboard.client_id
}

# --- User-Assigned Managed Identity for Container App -> Key Vault ---
resource "azurerm_user_assigned_identity" "backend" {
  name                = "id-${var.project_name}-backend"
  resource_group_name = azurerm_resource_group.main.name
  location            = azurerm_resource_group.main.location
}

# --- Azure Key Vault (Standard / RBAC / 7-day soft delete for clean teardown) ---
resource "azurerm_key_vault" "main" {
  name                       = "kv-${var.project_name}-${random_string.kv_suffix.result}"
  location                   = azurerm_resource_group.main.location
  resource_group_name        = azurerm_resource_group.main.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  rbac_authorization_enabled = true
  soft_delete_retention_days = 7
  purge_protection_enabled   = false

  tags = {
    Project   = var.project_name
    ManagedBy = "terraform"
  }
}

resource "azurerm_role_assignment" "deployer_kv_officer" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets Officer"
  principal_id         = data.azurerm_client_config.current.object_id
}

resource "azurerm_role_assignment" "backend_kv_user" {
  scope                = azurerm_key_vault.main.id
  role_definition_name = "Key Vault Secrets User"
  principal_id         = azurerm_user_assigned_identity.backend.principal_id
}

resource "time_sleep" "wait_for_kv_rbac" {
  create_duration = "30s"

  depends_on = [
    azurerm_role_assignment.deployer_kv_officer,
    azurerm_role_assignment.backend_kv_user
  ]
}

resource "azurerm_key_vault_secret" "aws_access_key_id" {
  name         = "aws-access-key-id"
  value        = var.aws_access_key_id
  key_vault_id = azurerm_key_vault.main.id

  depends_on = [time_sleep.wait_for_kv_rbac]
}

resource "azurerm_key_vault_secret" "aws_secret_access_key" {
  name         = "aws-secret-access-key"
  value        = var.aws_secret_access_key
  key_vault_id = azurerm_key_vault.main.id

  depends_on = [time_sleep.wait_for_kv_rbac]
}

# --- Log Analytics (5 GB/mo free tier, capped at 0.1 GB/day) & Container Apps Environment ---
resource "azurerm_log_analytics_workspace" "main" {
  name                = "law-${var.project_name}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  daily_quota_gb      = 0.1
}

resource "azurerm_container_app_environment" "main" {
  name                       = "cae-${var.project_name}"
  location                   = azurerm_resource_group.main.location
  resource_group_name        = azurerm_resource_group.main.name
  log_analytics_workspace_id = azurerm_log_analytics_workspace.main.id
}

# --- Azure Container App (Consumption, min_replicas = 0, ghcr.io) ---
resource "azurerm_container_app" "backend" {
  name                         = "ca-${var.project_name}-api"
  container_app_environment_id = azurerm_container_app_environment.main.id
  resource_group_name          = azurerm_resource_group.main.name
  revision_mode                = "Single"

  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.backend.id]
  }

  secret {
    name                = "aws-access-key-id"
    key_vault_secret_id = azurerm_key_vault_secret.aws_access_key_id.versionless_id
    identity            = azurerm_user_assigned_identity.backend.id
  }

  secret {
    name                = "aws-secret-access-key"
    key_vault_secret_id = azurerm_key_vault_secret.aws_secret_access_key.versionless_id
    identity            = azurerm_user_assigned_identity.backend.id
  }

  template {
    min_replicas = 0
    max_replicas = 2

    container {
      name   = "api"
      image  = var.backend_image
      cpu    = 0.25
      memory = "0.5Gi"

      env {
        name  = "AWS_REGION"
        value = var.aws_region
      }
      env {
        name  = "S3_BUCKET_NAME"
        value = var.s3_bucket_name
      }
      env {
        name  = "DYNAMODB_TABLE_NAME"
        value = var.dynamodb_table_name
      }
      env {
        name  = "ENTRA_TENANT_ID"
        value = "common"
      }
      env {
        name  = "ENTRA_CLIENT_ID"
        value = azuread_application.studyboard.client_id
      }
      env {
        name  = "ALLOWED_ORIGINS"
        value = "https://${azurerm_static_web_app.frontend.default_host_name},http://localhost:5173"
      }
      env {
        name        = "AWS_ACCESS_KEY_ID"
        secret_name = "aws-access-key-id"
      }
      env {
        name        = "AWS_SECRET_ACCESS_KEY"
        secret_name = "aws-secret-access-key"
      }

      liveness_probe {
        transport = "HTTP"
        path      = "/health"
        port      = 8000
      }
    }
  }

  ingress {
    external_enabled = true
    target_port      = 8000
    transport        = "auto"

    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }

  depends_on = [
    azurerm_key_vault_secret.aws_access_key_id,
    azurerm_key_vault_secret.aws_secret_access_key
  ]
}
