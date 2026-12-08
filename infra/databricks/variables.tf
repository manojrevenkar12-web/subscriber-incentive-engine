variable "workspace_url" {
  type = string
}

variable "env" {
  type    = string
  default = "staging"
}

variable "catalog" {
  type    = string
  default = "growth"
}

variable "artifact_path" {
  type        = string
  description = "Volume or workspace path holding the built wheel"
}

variable "spark_version" {
  type    = string
  default = "15.4.x-scala2.12"
}

variable "node_type" {
  type    = string
  default = "m6i.xlarge"
}

variable "alert_emails" {
  type    = list(string)
  default = []
}
