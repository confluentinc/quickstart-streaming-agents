output "tableflow_enabled" {
  value = local.enabled
}

output "storage_account_name" {
  description = "ADLS Gen2 account Tableflow writes to (use for the OneLake shortcut)."
  value       = local.enabled ? azurerm_storage_account.adls[0].name : null
}

output "storage_container_name" {
  value = local.enabled ? azurerm_storage_container.tableflow[0].name : null
}

output "azure_region" {
  description = "Fabric capacity and lakehouse must be in this region."
  value       = local.region
}

output "tableflow_topics_enabled" {
  value = sort(tolist(local.enabled_topics))
}
