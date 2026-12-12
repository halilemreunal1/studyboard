output "resource_group_name" {
  description = "Azure Resource Group name"
  value       = azurerm_resource_group.main.name
}

output "key_vault_name" {
  description = "Azure Key Vault name"
  value       = azurerm_key_vault.main.name
}

output "backend_url" {
  description = "Public HTTPS URL of the FastAPI Container App"
  value       = "https://${azurerm_container_app.backend.ingress[0].fqdn}"
}

output "frontend_url" {
  description = "Public HTTPS URL of the Azure Static Web App"
  value       = "https://${azurerm_static_web_app.frontend.default_host_name}"
}

output "entra_client_id" {
  description = "Entra ID App Registration Client ID for MSAL and JWT validation"
  value       = azuread_application.studyboard.client_id
}

output "entra_tenant_id" {
  description = "Azure Tenant ID"
  value       = data.azurerm_client_config.current.tenant_id
}

output "static_web_app_api_key" {
  description = "Deployment token for Azure Static Web Apps"
  value       = azurerm_static_web_app.frontend.api_key
  sensitive   = true
}
