# Databricks side: the nightly feature job (PySpark, the same code as src/sie/features/spark_job.py), the weekly
# retrain-evaluate-register job, and the Unity Catalog model the scorer bundle is exported from.

terraform {
  required_version = ">= 1.6"
  required_providers {
    databricks = { source = "databricks/databricks", version = "~> 1.50" }
  }
}

provider "databricks" {
  host = var.workspace_url
}

locals {
  wheel = "${var.artifact_path}/sie-0.1.0-py3-none-any.whl"
}

resource "databricks_job" "features" {
  name = "sie-${var.env}-features"
  schedule {
    quartz_cron_expression = "0 30 2 * * ?"
    timezone_id            = "Europe/Berlin"
  }
  job_cluster {
    job_cluster_key = "spark"
    new_cluster {
      spark_version = var.spark_version
      node_type_id  = var.node_type
      autoscale {
        min_workers = 1
        max_workers = 8
      }
      data_security_mode = "SINGLE_USER"
    }
  }
  task {
    task_key        = "customer_features"
    job_cluster_key = "spark"
    library {
      whl = local.wheel
    }
    python_wheel_task {
      package_name = "sie"
      entry_point  = "sie-features"
      parameters   = ["--events", "${var.catalog}.raw.subscription_events", "--accounts", "${var.catalog}.raw.accounts", "--out", "${var.catalog}.features.customer_week"]
    }
  }
  email_notifications {
    on_failure = var.alert_emails
  }
}

resource "databricks_job" "retrain" {
  name = "sie-${var.env}-retrain"
  schedule {
    quartz_cron_expression = "0 0 4 ? * MON"
    timezone_id            = "Europe/Berlin"
  }
  job_cluster {
    job_cluster_key = "train"
    new_cluster {
      spark_version      = var.spark_version
      node_type_id       = var.node_type
      num_workers        = 2
      data_security_mode = "SINGLE_USER"
    }
  }
  task {
    task_key        = "train_and_gate"
    job_cluster_key = "train"
    library {
      whl = local.wheel
    }
    python_wheel_task {
      package_name = "sie"
      entry_point  = "sie"
      parameters   = ["export"]
    }
  }
  task {
    task_key = "register"
    depends_on {
      task_key = "train_and_gate"
    }
    job_cluster_key = "train"
    library {
      whl = local.wheel
    }
    python_wheel_task {
      package_name = "sie"
      entry_point  = "sie"
      parameters   = ["register", "--tracking-uri", "databricks"]
    }
  }
  email_notifications {
    on_failure = var.alert_emails
  }
}

resource "databricks_registered_model" "engine" {
  name         = "subscriber_incentive_engine"
  catalog_name = var.catalog
  schema_name  = "models"
  comment      = "Value, churn, abuse and payment models plus guard; promoted only when the off-policy gate clears the compliant incumbent."
}
