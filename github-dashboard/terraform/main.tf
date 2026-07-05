data "azurerm_client_config" "current" {}

resource "random_string" "suffix" {
  length  = 6
  special = false
  upper   = false
}

locals {
  suffix = random_string.suffix.result
  name   = "${var.project_name}-${var.environment}-${local.suffix}"
  tags   = merge(var.tags, { environment = var.environment })
}

# ─────────────────────────────────────────────
# Resource Group
# ─────────────────────────────────────────────
resource "azurerm_resource_group" "main" {
  name     = "rg-${local.name}"
  location = var.location
  tags     = local.tags
}

# ─────────────────────────────────────────────
# Storage Account (Function state + Table Storage cache)
# ─────────────────────────────────────────────
resource "azurerm_storage_account" "main" {
  name                     = "st${replace(local.name, "-", "")}"
  resource_group_name      = azurerm_resource_group.main.name
  location                 = azurerm_resource_group.main.location
  account_tier             = "Standard"
  account_replication_type = "LRS"
  min_tls_version          = "TLS1_2"
  tags                     = local.tags
}

resource "azurerm_storage_table" "branches" {
  name                 = "Branches"
  storage_account_name = azurerm_storage_account.main.name
}

resource "azurerm_storage_table" "pull_requests" {
  name                 = "PullRequests"
  storage_account_name = azurerm_storage_account.main.name
}

resource "azurerm_storage_table" "repos" {
  name                 = "Repos"
  storage_account_name = azurerm_storage_account.main.name
}

# ─────────────────────────────────────────────
# Log Analytics Workspace (required by workspace-based App Insights)
# ─────────────────────────────────────────────
resource "azurerm_log_analytics_workspace" "main" {
  name                = "log-${local.name}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  sku                 = "PerGB2018"
  retention_in_days   = 30
  tags                = local.tags
}

# ─────────────────────────────────────────────
# Application Insights
# ─────────────────────────────────────────────
resource "azurerm_application_insights" "main" {
  name                = "appi-${local.name}"
  location            = azurerm_resource_group.main.location
  resource_group_name = azurerm_resource_group.main.name
  application_type    = "web"
  workspace_id        = azurerm_log_analytics_workspace.main.id
  tags                = local.tags
}

# ─────────────────────────────────────────────
# Key Vault
# ─────────────────────────────────────────────
resource "azurerm_key_vault" "main" {
  name                       = "kv-${local.name}"
  location                   = azurerm_resource_group.main.location
  resource_group_name        = azurerm_resource_group.main.name
  tenant_id                  = data.azurerm_client_config.current.tenant_id
  sku_name                   = "standard"
  soft_delete_retention_days = 7
  purge_protection_enabled   = false # set true for prod if compliance requires it
  tags                       = local.tags

  # Allow the deploying principal (CI/CD or developer) to manage secrets
  access_policy {
    tenant_id = data.azurerm_client_config.current.tenant_id
    object_id = data.azurerm_client_config.current.object_id

    secret_permissions = [
      "Get", "List", "Set", "Delete", "Purge"
    ]
  }
}

# Key Vault access policy for the Function App Managed Identity
resource "azurerm_key_vault_access_policy" "function_app" {
  key_vault_id = azurerm_key_vault.main.id
  tenant_id    = data.azurerm_client_config.current.tenant_id
  object_id    = azurerm_linux_function_app.main.identity[0].principal_id

  secret_permissions = ["Get", "List"]
}

# Placeholder secret — replace value via CI/CD or manually after deploy
resource "azurerm_key_vault_secret" "github_pat" {
  name         = "github-pat"
  value        = "REPLACE_WITH_ACTUAL_PAT"
  key_vault_id = azurerm_key_vault.main.id

  lifecycle {
    ignore_changes = [value] # Don't overwrite if already set
  }
}

# ─────────────────────────────────────────────
# Service Plan (Consumption)
# ─────────────────────────────────────────────
resource "azurerm_service_plan" "main" {
  name                = "asp-${local.name}"
  location            = "centralus" # Y1 Consumption quota unavailable in eastus for this subscription
  resource_group_name = azurerm_resource_group.main.name
  os_type             = "Linux"
  sku_name            = "Y1" # Consumption (serverless)
  tags                = local.tags
}

# ─────────────────────────────────────────────
# Function App
# ─────────────────────────────────────────────
resource "azurerm_linux_function_app" "main" {
  name                       = "func-${local.name}"
  location                   = "centralus" # co-located with service plan; Y1 quota unavailable in eastus
  resource_group_name        = azurerm_resource_group.main.name
  service_plan_id            = azurerm_service_plan.main.id
  storage_account_name       = azurerm_storage_account.main.name
  storage_account_access_key = azurerm_storage_account.main.primary_access_key
  tags                       = local.tags

  identity {
    type = "SystemAssigned"
  }

  site_config {
    application_stack {
      python_version = "3.11"
    }
    cors {
      allowed_origins     = ["https://${azurerm_static_web_app.main.default_host_name}"]
      support_credentials = false
    }
  }

  app_settings = {
    # GitHub Enterprise
    GITHUB_ENTERPRISE_HOSTNAME = var.github_enterprise_hostname
    GITHUB_ORG                 = var.github_org
    GITHUB_PAT                 = "@Microsoft.KeyVault(SecretUri=${azurerm_key_vault.main.vault_uri}secrets/github-pat/)"

    # Staleness thresholds
    STALE_BRANCH_DAYS  = tostring(var.stale_branch_days)
    AGING_BRANCH_DAYS  = tostring(var.aging_branch_days)
    ABANDONED_PR_DAYS  = tostring(var.abandoned_pr_days)
    CACHE_REFRESH_CRON = var.cache_refresh_cron

    # Storage
    STORAGE_ACCOUNT_NAME              = azurerm_storage_account.main.name
    STORAGE_ACCOUNT_CONNECTION_STRING = azurerm_storage_account.main.primary_connection_string

    # App Insights
    APPINSIGHTS_INSTRUMENTATIONKEY             = azurerm_application_insights.main.instrumentation_key
    APPLICATIONINSIGHTS_CONNECTION_STRING      = azurerm_application_insights.main.connection_string
    ApplicationInsightsAgent_EXTENSION_VERSION = "~3"

    # Runtime
    FUNCTIONS_WORKER_RUNTIME = "python"
    AzureWebJobsStorage      = azurerm_storage_account.main.primary_connection_string
  }

  depends_on = [azurerm_key_vault.main]
}

# ─────────────────────────────────────────────
# Static Web App
# ─────────────────────────────────────────────
resource "azurerm_static_web_app" "main" {
  name                = "swa-${local.name}"
  location            = "eastus2" # staticSites not available in eastus; eastus2 is nearest supported region
  resource_group_name = azurerm_resource_group.main.name
  sku_tier            = "Free"
  sku_size            = "Free"
  tags                = local.tags
}
