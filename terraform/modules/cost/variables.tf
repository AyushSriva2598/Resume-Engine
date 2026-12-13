variable "project_prefix" {
  type = string
}

variable "budget_limit" {
  description = "Monthly budget limit in USD"
  type        = string
  default     = "10"
}

variable "alert_email" {
  description = "Email for budget alerts (empty = no notifications)"
  type        = string
  default     = ""
}
