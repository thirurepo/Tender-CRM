# The CRM background jobs this app owns, as data.
#
# To add a job: write the function, add one entry here, and run `bench migrate`
# (the after_migrate hook runs seed_cron_jobs, which creates the CRM Cron Job record). Nothing else needs wiring —
# the single scheduler entry in hooks.py dispatches every job listed here.
#
# Jobs are hard-coded rather than free-text in the UI so nobody can point the
# scheduler at arbitrary code. What an administrator controls from the UI is
# whether a job runs and when; the values below are only the *initial* schedule,
# and are never re-applied to a job that already exists.
#
# A job function takes no arguments. It may return a dict; its JSON is stored on
# the run's log, and an integer under "processed" fills Records Processed.
# Anything it prints is captured too. Raising marks the run Failed.
#
# Keys per entry: job_name, method, description, frequency (a CRM Cron Job
# Frequency option), and optionally run_at_time / day_of_week / day_of_month /
# cron_expression (for "Custom Cron").

JOBS = [
    {
        "job_name": "Refresh Project Account Timesheet Hours",
        "method": "tender_crm.project_account_hours.refresh_timesheet_hours",
        "description": (
            "Recomputes Timesheet Hours and Last Timesheet Date on every Project Account. "
            "Safety net for the live refresh on Flexi Timesheet save (imports, bulk SQL)."
        ),
        "frequency": "Hourly",
    },
    {
        "job_name": "Billing Problem Client Email",
        "method": "tender_crm.billing_problem_alert.cron_billing_problem_client_email",
        "description": (
            "Emails a client's account owner, follow-up owner, territory CRM members and developers "
            "when its status changes to Billing Problem - Stop Work, and sends each user a Teams "
            "message via a Notification Log. The first run only records current statuses and sends nothing."
        ),
        "frequency": "Every Minute",
    },
    {
        "job_name": "Client Status Active to Inactive",
        "method": "tender_crm.client_status_sync.cron_client_status_active_to_inactive",
        "description": (
            "Checks the Flexi Timesheet of the last working day (per the holiday list). Inactive "
            "clients with billing hours are marked Active Client; Active clients with none are "
            "marked Inactive Client, with a comment on the client. Skipped when nobody logged hours."
        ),
        "frequency": "Daily",
        "run_at_time": "06:00:00",
    },
    {
        "job_name": "Clear CRM Cron Logs",
        "method": "tender_crm.cron_runner.clear_old_logs",
        "description": "Deletes finished CRM Cron Log rows older than 60 days so run history stays bounded.",
        "frequency": "Daily",
        "run_at_time": "02:00:00",
    },
]
