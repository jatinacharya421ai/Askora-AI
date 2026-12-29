terraform {
  required_version = ">= 1.7"
  required_providers {
    google = {
      source  = "hashicorp/google"
      version = ">= 6.0, < 8.0"
    }
  }
  # terraform init -backend-config="bucket=YOUR_PROJECT-tfstate"
  backend "gcs" {
    prefix = "askora"
  }
}

provider "google" {
  project = var.project_id
  region  = var.region
}
