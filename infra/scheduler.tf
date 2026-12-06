# --- Keep-alive of the Supabase database ---
# The free Supabase project is paused after 7 days without database activity
# (and the app then fails until it is restored by hand). /health/db runs a
# `SELECT 1`. Every day, well within the 7 days even if some runs fail.
# Free: Cloud Scheduler gives 3 jobs per billing account, the calls are within
# the Cloud Run free tier. The service is public: no authentication needed

resource "google_cloud_scheduler_job" "database_keepalive" {
  name        = "bobobidou-database-keepalive"
  description = "GET /health/db, so that the free Supabase project is not paused"
  region      = var.region
  schedule    = "17 4 * * *" # every day, 04:17
  time_zone   = "Europe/Paris"

  # Cold start of the service + database connection
  attempt_deadline = "60s"

  retry_config {
    retry_count          = 3
    min_backoff_duration = "60s"
    max_backoff_duration = "600s"
  }

  http_target {
    http_method = "GET"
    uri         = "${google_cloud_run_v2_service.backend.uri}/health/db"
  }

  depends_on = [google_project_service.apis]
}
