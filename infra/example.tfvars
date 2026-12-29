project_id          = "your-project"
project_number      = "000000000000"
github_repo         = "you/askora"
gcs_bucket          = "your-project-askora-files"
firebase_project_id = "your-firebase-project"
qdrant_url          = "https://your-cluster.cloud.qdrant.io:6333"
# Name here only the optional secrets you gave to bootstrap.sh. For payments, also set
# razorpay_key_id and add "RAZORPAY_KEY_SECRET" and "RAZORPAY_WEBHOOK_SECRET".
optional_secrets = []
models = {
  CHAT_MODEL      = "google:gemini-3.5-flash-lite"
  CODING_MODEL    = "google:gemini-3.5-flash-lite"
  DOCUMENTS_MODEL = "google:gemini-3.5-flash-lite"
  ROUTER_MODEL    = "google:gemini-3.1-flash-lite"
  FALLBACK_MODEL  = "google:gemini-3.1-flash-lite"
}
