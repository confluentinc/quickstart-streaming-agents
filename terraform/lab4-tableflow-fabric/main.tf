# Tableflow -> ADLS Gen2 (Iceberg) for Microsoft Fabric.
# Fabric reads the data through OneLake shortcuts (manual or scripted; see
# LAB4-Walkthrough.md, step 5). Everything here is Azure-only and gated by
# var.enable_tableflow_fabric.

data "terraform_remote_state" "core" {
  backend = "local"
  config = {
    path = "../core/terraform.tfstate"
  }
}

locals {
  enabled        = var.enable_tableflow_fabric
  region         = data.terraform_remote_state.core.outputs.cloud_region
  suffix         = data.terraform_remote_state.core.outputs.random_id
  environment_id = data.terraform_remote_state.core.outputs.confluent_environment_id
  cluster_id     = data.terraform_remote_state.core.outputs.confluent_kafka_cluster_id

  # Storage account names: 3-24 chars, lowercase letters and digits only.
  storage_account_name = substr(lower(replace("lab4tf${local.suffix}", "/[^a-z0-9]/", "")), 0, 24)
  container_name       = "tableflow"

  enabled_topics = local.enabled ? toset([for t, on in var.tableflow_topics : t if on]) : toset([])
}

check "azure_only" {
  assert {
    condition     = data.terraform_remote_state.core.outputs.cloud_provider == "azure"
    error_message = "lab4-tableflow-fabric supports Azure deployments only."
  }
}

# --- Azure storage ---------------------------------------------------------

resource "azurerm_resource_group" "tableflow" {
  count    = local.enabled ? 1 : 0
  name     = var.resource_group_name
  location = local.region
}

resource "azurerm_storage_account" "adls" {
  count                    = local.enabled ? 1 : 0
  name                     = local.storage_account_name
  resource_group_name      = azurerm_resource_group.tableflow[0].name
  location                 = azurerm_resource_group.tableflow[0].location
  account_tier             = "Standard"
  account_replication_type = "LRS"
  is_hns_enabled           = true
}

resource "azurerm_storage_container" "tableflow" {
  count                 = local.enabled ? 1 : 0
  name                  = local.container_name
  storage_account_id    = azurerm_storage_account.adls[0].id
  container_access_type = "private"
}

# --- Confluent provider integration (two-step) -----------------------------

resource "confluent_provider_integration_setup" "azure" {
  count        = local.enabled ? 1 : 0
  display_name = "lab4-adls-integration-${local.suffix}"
  cloud        = "AZURE"

  environment {
    id = local.environment_id
  }
}

resource "confluent_provider_integration_authorization" "azure" {
  count                   = local.enabled ? 1 : 0
  provider_integration_id = confluent_provider_integration_setup.azure[0].id

  environment {
    id = local.environment_id
  }

  azure {
    customer_azure_tenant_id = var.azure_tenant_id
  }
}

# --- Grant Confluent's service principal access to the storage account -----

resource "azuread_service_principal" "confluent" {
  count     = local.enabled ? 1 : 0
  client_id = confluent_provider_integration_authorization.azure[0].azure[0].confluent_multi_tenant_app_id
}

resource "azurerm_role_assignment" "confluent_blob_contributor" {
  count                            = local.enabled ? 1 : 0
  scope                            = azurerm_storage_account.adls[0].id
  role_definition_name             = "Storage Blob Data Contributor"
  principal_id                     = azuread_service_principal.confluent[0].object_id
  skip_service_principal_aad_check = true
}

resource "azurerm_role_assignment" "confluent_rg_reader" {
  count                            = local.enabled ? 1 : 0
  scope                            = azurerm_resource_group.tableflow[0].id
  role_definition_name             = "Reader"
  principal_id                     = azuread_service_principal.confluent[0].object_id
  skip_service_principal_aad_check = true
}

# RBAC propagation can lag; Tableflow fails if it starts before access exists.
resource "time_sleep" "rbac" {
  count           = local.enabled ? 1 : 0
  create_duration = "60s"

  depends_on = [
    azurerm_role_assignment.confluent_blob_contributor,
    azurerm_role_assignment.confluent_rg_reader,
  ]
}

# --- Tableflow API key -----------------------------------------------------
# Tableflow rejects cluster-scoped Kafka keys and Cloud keys in the topic's
# credentials block; it needs a Tableflow-scoped key. Owned by the Lab 4
# app-manager service account (EnvironmentAdmin).

resource "confluent_api_key" "tableflow" {
  count        = local.enabled ? 1 : 0
  display_name = "lab4-tableflow-api-key-${local.suffix}"
  description  = "Tableflow API key for Lab 4 Fabric demo"

  owner {
    id          = data.terraform_remote_state.core.outputs.app_manager_service_account_id
    api_version = "iam/v2"
    kind        = "ServiceAccount"
  }

  managed_resource {
    id          = "tableflow"
    api_version = "tableflow/v1"
    kind        = "Tableflow"

    environment {
      id = local.environment_id
    }
  }
}

# --- Tableflow topics (Iceberg only; Delta is unreadable by Fabric SQL) ----

resource "confluent_tableflow_topic" "this" {
  for_each = local.enabled_topics

  display_name  = each.key
  table_formats = ["ICEBERG"]
  retention_ms  = var.snapshot_retention_ms

  environment {
    id = local.environment_id
  }
  kafka_cluster {
    id = local.cluster_id
  }

  azure_data_lake_storage_gen_2 {
    container_name          = azurerm_storage_container.tableflow[0].name
    storage_account_name    = azurerm_storage_account.adls[0].name
    provider_integration_id = confluent_provider_integration_setup.azure[0].id
  }

  credentials {
    key    = confluent_api_key.tableflow[0].id
    secret = confluent_api_key.tableflow[0].secret
  }

  depends_on = [time_sleep.rbac]
}
