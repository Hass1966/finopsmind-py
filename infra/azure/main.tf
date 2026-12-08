# Azure reference deployment: Container Apps (API + 3 MCP modules, zone redundant) in a VNet,
# Azure Database for PostgreSQL Flexible Server (zone redundant HA), Azure OpenAI via managed identity,
# Key Vault, Log Analytics. Region uksouth.

terraform {
  required_version = ">= 1.6"
  required_providers {
    azurerm = { source = "hashicorp/azurerm", version = "~> 4.0" }
  }
}

provider "azurerm" {
  features {}
}

variable "location" { default = "uksouth" }
variable "name" { default = "finopsmind" }
variable "image" { description = "ACR image URI" }
variable "openai_deployment" { default = "gpt-4o" }

resource "azurerm_resource_group" "rg" {
  name     = "rg-${var.name}"
  location = var.location
}

resource "azurerm_log_analytics_workspace" "law" {
  name                = "law-${var.name}"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
  retention_in_days   = 30
}

resource "azurerm_virtual_network" "vnet" {
  name                = "vnet-${var.name}"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
  address_space       = ["10.30.0.0/16"]
}

resource "azurerm_subnet" "apps" {
  name                 = "snet-apps"
  resource_group_name  = azurerm_resource_group.rg.name
  virtual_network_name = azurerm_virtual_network.vnet.name
  address_prefixes     = ["10.30.0.0/23"]
  delegation {
    name = "aca"
    service_delegation { name = "Microsoft.App/environments" }
  }
}

resource "azurerm_subnet" "db" {
  name                 = "snet-db"
  resource_group_name  = azurerm_resource_group.rg.name
  virtual_network_name = azurerm_virtual_network.vnet.name
  address_prefixes     = ["10.30.4.0/24"]
  delegation {
    name = "pg"
    service_delegation { name = "Microsoft.DBforPostgreSQL/flexibleServers" }
  }
}

# ---------- Identity ----------
resource "azurerm_user_assigned_identity" "app" {
  name                = "id-${var.name}"
  location            = var.location
  resource_group_name = azurerm_resource_group.rg.name
}

# ---------- Data tier ----------
resource "azurerm_private_dns_zone" "pg" {
  name                = "${var.name}.postgres.database.azure.com"
  resource_group_name = azurerm_resource_group.rg.name
}

resource "azurerm_private_dns_zone_virtual_network_link" "pg" {
  name                  = "pg-link"
  resource_group_name   = azurerm_resource_group.rg.name
  private_dns_zone_name = azurerm_private_dns_zone.pg.name
  virtual_network_id    = azurerm_virtual_network.vnet.id
}

resource "azurerm_postgresql_flexible_server" "pg" {
  name                          = "psql-${var.name}"
  location                      = var.location
  resource_group_name           = azurerm_resource_group.rg.name
  version                       = "16"
  sku_name                      = "GP_Standard_D2ds_v5"
  storage_mb                    = 65536
  delegated_subnet_id           = azurerm_subnet.db.id
  private_dns_zone_id           = azurerm_private_dns_zone.pg.id
  public_network_access_enabled = false
  zone                          = "1"
  high_availability {
    mode                      = "ZoneRedundant"
    standby_availability_zone = "2"
  }
  authentication {
    active_directory_auth_enabled = true # managed identity login, no passwords in the app
    password_auth_enabled         = false
  }
  depends_on = [azurerm_private_dns_zone_virtual_network_link.pg]
}

# ---------- AI ----------
resource "azurerm_cognitive_account" "openai" {
  name                  = "oai-${var.name}"
  location              = var.location
  resource_group_name   = azurerm_resource_group.rg.name
  kind                  = "OpenAI"
  sku_name              = "S0"
  custom_subdomain_name = "oai-${var.name}"
  local_auth_enabled    = false # Entra ID only
}

resource "azurerm_cognitive_deployment" "chat" {
  name                 = var.openai_deployment
  cognitive_account_id = azurerm_cognitive_account.openai.id
  model {
    format  = "OpenAI"
    name    = "gpt-4o"
    version = "2024-08-06"
  }
  sku {
    name     = "Standard"
    capacity = 10
  }
}

resource "azurerm_role_assignment" "openai_user" {
  scope                = azurerm_cognitive_account.openai.id
  role_definition_name = "Cognitive Services OpenAI User"
  principal_id         = azurerm_user_assigned_identity.app.principal_id
}

resource "azurerm_role_assignment" "cost_reader" {
  scope                = "/subscriptions/${data.azurerm_client_config.current.subscription_id}"
  role_definition_name = "Cost Management Reader"
  principal_id         = azurerm_user_assigned_identity.app.principal_id
}

data "azurerm_client_config" "current" {}

# ---------- App tier ----------
resource "azurerm_container_app_environment" "env" {
  name                           = "cae-${var.name}"
  location                       = var.location
  resource_group_name            = azurerm_resource_group.rg.name
  log_analytics_workspace_id     = azurerm_log_analytics_workspace.law.id
  infrastructure_subnet_id       = azurerm_subnet.apps.id
  zone_redundancy_enabled        = true
}

locals {
  services = {
    api         = { command = ["finopsmind-api"], port = 8080, external = true }
    cost        = { command = ["finopsmind-cost-mcp", "--http"], port = 8000, external = false }
    salesforce  = { command = ["finopsmind-salesforce-mcp", "--http"], port = 8000, external = false }
    oracle      = { command = ["finopsmind-oracle-mcp", "--http"], port = 8000, external = false }
    sap         = { command = ["finopsmind-sap-mcp", "--http"], port = 8000, external = false }
    appmod      = { command = ["finopsmind-appmod-mcp", "--http"], port = 8000, external = false }
    remediation = { command = ["finopsmind-remediation-mcp", "--http"], port = 8000, external = false }
  }
}

resource "azurerm_container_app" "svc" {
  for_each                     = local.services
  name                         = "ca-${var.name}-${each.key}"
  container_app_environment_id = azurerm_container_app_environment.env.id
  resource_group_name          = azurerm_resource_group.rg.name
  revision_mode                = "Single"
  identity {
    type         = "UserAssigned"
    identity_ids = [azurerm_user_assigned_identity.app.id]
  }
  ingress {
    external_enabled = each.value.external # only the API is internet facing
    target_port      = each.value.port
    traffic_weight {
      latest_revision = true
      percentage      = 100
    }
  }
  template {
    min_replicas = 2
    max_replicas = 6
    container {
      name    = each.key
      image   = var.image
      command = each.value.command
      cpu     = 0.5
      memory  = "1Gi"
      env {
        name  = "FINOPSMIND_LLM_PROVIDER"
        value = "azure_openai"
      }
      env {
        name  = "FINOPSMIND_LLM_MODEL"
        value = var.openai_deployment
      }
      env {
        name  = "AZURE_OPENAI_ENDPOINT"
        value = azurerm_cognitive_account.openai.endpoint
      }
      env {
        name  = "AZURE_CLIENT_ID"
        value = azurerm_user_assigned_identity.app.client_id
      }
    }
  }
}

output "api_fqdn" { value = azurerm_container_app.svc["api"].latest_revision_fqdn }
