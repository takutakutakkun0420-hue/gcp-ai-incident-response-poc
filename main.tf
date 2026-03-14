# -----------------------------------------------------------------------------
# AI Incident Response PoC - GCP Infrastructure
# -----------------------------------------------------------------------------
#
# This Terraform configuration provisions:
#   - A Pub/Sub topic for alert notifications (e.g. from Cloud Monitoring)
#   - A Cloud Run service that runs the FastAPI webhook receiver
#
# Prerequisites:
#   - Build and push the container image to Artifact Registry (or use provided image).
#   - Enable APIs: run.googleapis.com, pubsub.googleapis.com, artifactregistry.googleapis.com
#
# Usage:
#   terraform init
#   terraform plan -var="project_id=YOUR_PROJECT" -var="container_image=REGION-docker.pkg.dev/PROJECT/REPO/IMAGE:TAG"
#   terraform apply
# -----------------------------------------------------------------------------

terraform {
  required_version = ">= 1.5.0"

  required_providers {
    google = {
      source  = "hashicorp/google"
      version = "~> 5.0"
    }
  }
}

# -----------------------------------------------------------------------------
# Variables
# -----------------------------------------------------------------------------

variable "project_id" {
  type        = string
  description = "GCP project ID where resources will be created."
}

variable "region" {
  type        = string
  default     = "us-central1"
  description = "Region for Cloud Run and Pub/Sub (e.g. us-central1)."
}

variable "service_name" {
  type        = string
  default     = "ai-incident-response-poc"
  description = "Name of the Cloud Run service."
}

variable "container_image" {
  type        = string
  description = "Full container image URL for the FastAPI app (e.g. us-central1-docker.pkg.dev/PROJECT_ID/REPO/IMAGE:TAG). Build and push before apply."
}

variable "pubsub_topic_name" {
  type        = string
  default     = "monitoring-alerts"
  description = "Name of the Pub/Sub topic for alert notifications."
}

# -----------------------------------------------------------------------------
# Provider
# -----------------------------------------------------------------------------

provider "google" {
  project = var.project_id
  region  = var.region
}

# -----------------------------------------------------------------------------
# Pub/Sub topic for alert notifications
# -----------------------------------------------------------------------------
# Cloud Monitoring can publish to Pub/Sub; this topic can be used as a
# notification channel or for future serverless processing (e.g. Cloud Run
# triggered by Pub/Sub push).

resource "google_pubsub_topic" "alerts" {
  name = var.pubsub_topic_name

  labels = {
    purpose = "ai-incident-response-poc"
  }
}

# -----------------------------------------------------------------------------
# Cloud Run service (FastAPI webhook receiver)
# -----------------------------------------------------------------------------

resource "google_cloud_run_v2_service" "webhook_receiver" {
  name     = var.service_name
  location = var.region
  ingress  = "INGRESS_TRAFFIC_ALL"

  template {
    containers {
      image = var.container_image

      ports {
        container_port = 8080
      }

      resources {
        limits = {
          cpu    = "1"
          memory = "512Mi"
        }
        cpu_idle          = true
        startup_cpu_boost = false
      }

      startup_probe {
        http_get {
          path = "/health"
          port = 8080
        }
        initial_delay_seconds = 5
        period_seconds        = 10
        failure_threshold     = 3
      }

      liveness_probe {
        http_get {
          path = "/health"
          port = 8080
        }
        period_seconds    = 30
        failure_threshold = 3
      }
    }

    scaling {
      min_instance_count = 0
      max_instance_count = 3
    }
  }
}

# Allow unauthenticated invocations so Cloud Monitoring webhook (HTTP POST)
# can reach the service. For production, consider IAM-based auth and a
# push subscription or Cloud Scheduler with a signed URL.
resource "google_cloud_run_v2_service_iam_member" "public_invoke" {
  name     = google_cloud_run_v2_service.webhook_receiver.name
  location = google_cloud_run_v2_service.webhook_receiver.location

  role   = "roles/run.invoker"
  member = "allUsers"
}

# -----------------------------------------------------------------------------
# Outputs
# -----------------------------------------------------------------------------

output "cloud_run_url" {
  value       = google_cloud_run_v2_service.webhook_receiver.uri
  description = "URL of the deployed Cloud Run service (webhook endpoint: <url>/webhook/alert)."
}

output "pubsub_topic_name" {
  value       = google_pubsub_topic.alerts.name
  description = "Name of the Pub/Sub topic for monitoring alerts."
}

output "pubsub_topic_id" {
  value       = google_pubsub_topic.alerts.id
  description = "Full resource ID of the Pub/Sub topic."
}
