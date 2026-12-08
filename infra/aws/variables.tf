variable "env" {
  type    = string
  default = "staging"
  validation {
    condition     = contains(["staging", "prod"], var.env)
    error_message = "env must be staging or prod."
  }
}

variable "region" {
  type    = string
  default = "eu-west-1"
}

variable "vpc_id" {
  type = string
}

variable "private_subnet_ids" {
  type = list(string)
}

variable "internal_cidrs" {
  type    = list(string)
  default = ["10.0.0.0/8"]
}

variable "scorer_image" {
  type        = string
  description = "ECR image of serving/scorer, tagged with the bundle version it carries"
}

variable "scorer_tasks" {
  type    = number
  default = 2
}

variable "raw_event_retention_days" {
  type    = number
  default = 400
}
