variable "project_id" { type = string }
variable "project_number" { type = string }
variable "region" {
  type    = string
  default = "asia-south1"
}
variable "github_repo" {
  type        = string
  description = "owner/name of the only repository allowed to deploy"
}
variable "gcs_bucket" { type = string }
variable "firebase_project_id" { type = string }
variable "razorpay_key_id" {
  type        = string
  description = "Leave empty to launch with buying switched off"
  default     = ""
}
variable "qdrant_url" { type = string }
variable "starting_credits" {
  type    = number
  default = 50
}
variable "daily_request_cap" {
  type    = number
  default = 1500
}
variable "models" {
  type        = map(string)
  description = "Agent model settings, for example CHAT_MODEL"
  default     = {}
}
variable "optional_secrets" {
  type        = set(string)
  description = "Optional secrets that bootstrap.sh created: GROQ_API_KEY, TAVILY_API_KEY, RAZORPAY_KEY_SECRET, RAZORPAY_WEBHOOK_SECRET"
  default     = []
  validation {
    condition     = length(setsubtract(var.optional_secrets, ["GROQ_API_KEY", "TAVILY_API_KEY", "RAZORPAY_KEY_SECRET", "RAZORPAY_WEBHOOK_SECRET"])) == 0
    error_message = "Only GROQ_API_KEY, TAVILY_API_KEY, RAZORPAY_KEY_SECRET and RAZORPAY_WEBHOOK_SECRET are optional."
  }
}
variable "max_instances" {
  type    = number
  default = 2
}
variable "agent_min_instances" {
  type    = number
  default = 0
}
