# Runs the jobs listed in cron_registry.py and records every run in CRM Cron Log.
#
# Why one dispatcher instead of one scheduler_events entry per job: hooks.py is
# fixed at deploy time, but the point of CRM Cron Job is that an administrator can
# switch a job off or move it without one. So hooks.py registers only `dispatch`
# (every minute); `dispatch` reads the CRM Cron Job rows and decides what is due.
#
# Each due job runs in its own background worker job, so a slow or crashing job
# cannot hold up or take down the others, and its output is captured per run.

import contextlib
import io
import json
from datetime import datetime

import frappe
from croniter import croniter
from frappe import _
from frappe.utils import add_to_date, flt, now_datetime

JOB = "CRM Cron Job"
LOG = "CRM Cron Log"

# Every CRM cron job runs as this user, whoever queued it (the scheduler, or a
# person pressing Run Now), so documents a job creates or changes — Notification
# Logs, emails, field updates — are owned by one known service account and the
# audit trail does not depend on who clicked. Who actually queued a manual run is
# kept on the log (Triggered By).
RUN_AS_USER = "erp@tendersoftware.in"

# Longest a single job may run before the worker kills it, and therefore the
# longest a "Running" log is trusted before the job may be started again.
JOB_TIMEOUT = 1800

_MINUTE_FREQUENCIES = {
    "Every Minute": "* * * * *",
    "Every 5 Minutes": "*/5 * * * *",
    "Every 15 Minutes": "*/15 * * * *",
    "Hourly": "0 * * * *",
}
_WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"]


# --- Scheduling ------------------------------------------------------------


def build_cron_expression(doc):
    """Translate Frequency (+ time / day) into a five-field cron expression."""
    if doc.frequency in _MINUTE_FREQUENCIES:
        return _MINUTE_FREQUENCIES[doc.frequency]
    if doc.frequency == "Custom Cron":
        return (doc.cron_expression or "").strip()

    # Daily / Weekly / Monthly all fire at a time of day.
    time_of_day = frappe.utils.get_time(doc.run_at_time or "00:00:00")
    base = f"{time_of_day.minute} {time_of_day.hour}"
    if doc.frequency == "Daily":
        return f"{base} * * *"
    if doc.frequency == "Weekly":
        return f"{base} * * {_WEEKDAYS.index(doc.day_of_week or 'Monday')}"
    if doc.frequency == "Monthly":
        day = int(doc.day_of_month or 1)
        if not 1 <= day <= 28:
            frappe.throw(_("Day of Month must be between 1 and 28 so the job runs in every month."))
        return f"{base} {day} * *"
    frappe.throw(_("Unknown frequency {0}").format(doc.frequency))


def apply_schedule(doc):
    """Validate-time hook: derive the cron expression and the next run time."""
    doc.cron_expression = build_cron_expression(doc)
    if not croniter.is_valid(doc.cron_expression):
        frappe.throw(_("{0} is not a valid cron expression.").format(doc.cron_expression))
    # A schedule change must take effect now, not after the old next_run.
    doc.next_run = croniter(doc.cron_expression, now_datetime()).get_next(datetime)


def _next_after(expression, moment):
    return croniter(expression, moment).get_next(datetime)


# --- Dispatch --------------------------------------------------------------


def dispatch():
    """Scheduler entry point (every minute): enqueue every enabled job that is due."""
    now = now_datetime()
    for job in frappe.get_all(
        JOB, filters={"enabled": 1}, fields=["name", "cron_expression", "next_run"]
    ):
        if not job.cron_expression or not croniter.is_valid(job.cron_expression):
            continue
        if job.next_run and job.next_run > now:
            continue
        # Advance first, so a slow enqueue or a long run cannot make the next
        # tick fire the same job again.
        frappe.db.set_value(
            JOB, job.name, "next_run", _next_after(job.cron_expression, now), update_modified=False
        )
        if not job.next_run:
            continue  # first sight of this job: schedule it, don't run it
        frappe.db.commit()
        enqueue_job(job.name, trigger="Scheduler")


def enqueue_job(job_name, trigger="Scheduler"):
    """Queue one run. A job already queued or running is not queued twice."""
    frappe.enqueue(
        "tender_crm.cron_runner.run_job",
        queue="long",
        timeout=JOB_TIMEOUT,
        job_id=f"crm_cron::{frappe.local.site}::{job_name}",
        deduplicate=True,
        # Not `job_name`: frappe.enqueue takes that keyword for itself (the RQ job's
        # label) and would swallow it instead of passing it to run_job.
        cron_job=job_name,
        trigger=trigger,
        triggered_by=frappe.session.user,
    )


# --- Execution -------------------------------------------------------------


def run_job(cron_job, trigger="Scheduler", triggered_by=None):
    """Run one job now, recording the run. A job's own failure goes in the log."""
    job_name = cron_job
    # Refuse rather than quietly fall back to another user: a job running as the
    # wrong account is worse than one that does not run, and the failure is loud.
    if not frappe.db.get_value("User", RUN_AS_USER, "enabled"):
        frappe.throw(_("CRM cron jobs run as {0}, which is missing or disabled.").format(RUN_AS_USER))
    triggered_by = RUN_AS_USER if trigger == "Scheduler" else (triggered_by or frappe.session.user)
    frappe.set_user(RUN_AS_USER)

    job = frappe.get_doc(JOB, job_name)
    log = frappe.get_doc(
        {
            "doctype": LOG,
            "cron_job": job_name,
            "status": "Running",
            "trigger": trigger,
            "started_at": now_datetime(),
            "triggered_by": triggered_by,
        }
    ).insert(ignore_permissions=True)
    frappe.db.set_value(JOB, job_name, "last_status", "Running", update_modified=False)
    frappe.db.commit()  # make "Running" visible while the job works

    buffer = io.StringIO()
    result, error = None, None
    started = now_datetime()
    try:
        with contextlib.redirect_stdout(buffer):
            result = frappe.get_attr(job.method)()
        frappe.db.commit()
    except Exception:
        frappe.db.rollback()  # discard whatever the job half-wrote
        error = frappe.get_traceback()

    _finish(job, log, started, result, buffer.getvalue(), error)


def _finish(job, log, started, result, output, error):
    ended = now_datetime()
    duration = flt((ended - started).total_seconds(), 2)
    status = "Failed" if error else "Success"

    processed = result.get("processed") if isinstance(result, dict) else None
    log.db_set(
        {
            "status": status,
            "ended_at": ended,
            "duration": duration,
            "records_processed": processed if isinstance(processed, int) else 0,
            "result": json.dumps(result, default=str, indent=1) if result is not None else "",
            "output": output,
            "error": error or "",
        },
        update_modified=False,
    )
    frappe.db.set_value(
        JOB,
        job.name,
        {
            "last_run": started,
            "last_status": status,
            "last_duration": duration,
            "last_result": log.result,
            "run_count": (job.run_count or 0) + 1,
            "failure_count": (job.failure_count or 0) + (1 if error else 0),
        },
        update_modified=False,
    )
    frappe.db.commit()


# --- Built-in job ----------------------------------------------------------


def clear_old_logs():
    """Registered job: trim CRM Cron Log history."""
    from tender_crm.tender_crm.doctype.crm_cron_log.crm_cron_log import CRMCronLog, RETENTION_DAYS

    CRMCronLog.clear_old_logs(RETENTION_DAYS)
    return {"retention_days": RETENTION_DAYS}
