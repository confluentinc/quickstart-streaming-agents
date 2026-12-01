variable "enable_tableflow_fabric" {
  description = "Master toggle. false (default) creates nothing, so you can enable Tableflow live during the demo with -var enable_tableflow_fabric=true."
  type        = bool
  default     = false
}

variable "azure_subscription_id" {
  description = "Azure subscription that hosts the ADLS Gen2 account (and Fabric capacity)."
  type        = string
}

variable "azure_tenant_id" {
  description = "Azure tenant ID. Used for the Tableflow provider integration."
  type        = string
}

variable "resource_group_name" {
  description = "Resource group to create for the Tableflow storage account."
  type        = string
  default     = "lab4-tableflow-fabric-rg"
}

variable "tableflow_topics" {
  description = "Which Lab 4 topics to sync to Iceberg. The topic must already exist (claims_anomalies_by_city and claims_reviewed are created in the Flink UI during the walkthrough). Apply again after creating them."
  type        = map(bool)
  default = {
    claims                   = true
    claims_anomalies_by_city = false
    claims_reviewed          = false
  }
}

variable "snapshot_retention_ms" {
  description = "Iceberg snapshot retention in ms."
  type        = number
  default     = 86400000 # 1 day
}
