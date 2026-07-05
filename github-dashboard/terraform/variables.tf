variable "location" {
  description = "Azure region for all resources"
  type        = string
  default     = "eastus"
}

variable "environment" {
  description = "Deployment environment (dev, staging, prod)"
  type        = string
  default     = "prod"

  validation {
    condition     = contains(["dev", "staging", "prod"], var.environment)
    error_message = "environment must be one of: dev, staging, prod"
  }
}

variable "project_name" {
  description = "Short project identifier used in resource naming"
  type        = string
  default     = "ghubdash"
}

variable "github_enterprise_hostname" {
  description = "Hostname of your GitHub Enterprise instance (e.g. github.mycompany.com)"
  type        = string
}

variable "github_org" {
  description = "GitHub organization name"
  type        = string
}

variable "cache_refresh_cron" {
  description = "NCRONTAB expression for cache refresh timer (default: every 30 minutes)"
  type        = string
  default     = "0 */30 * * * *"
}

variable "stale_branch_days" {
  description = "Days since last commit before a branch is marked stale"
  type        = number
  default     = 90
}

variable "aging_branch_days" {
  description = "Days since last commit before a branch is marked aging"
  type        = number
  default     = 30
}

variable "abandoned_pr_days" {
  description = "Days of inactivity before a PR is marked abandoned"
  type        = number
  default     = 30
}

variable "tags" {
  description = "Common tags applied to all resources"
  type        = map(string)
  default = {
    project   = "github-dashboard"
    managedBy = "terraform"
  }
}
