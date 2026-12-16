# One row per run of a CRM Cron Job: when it ran, how long it took, what it
# returned and printed, and the traceback if it failed. Written only by
# tender_crm.cron_runner; the form is read-only so history cannot be edited.

import frappe
from frappe.model.document import Document
from frappe.utils import add_days, now_datetime

# Logs older than this are removed by the "Clear CRM Cron Logs" job. A job that
# runs every minute writes ~1,440 rows a day, so history must be bounded.
RETENTION_DAYS = 60


class CRMCronLog(Document):
    @staticmethod
    def clear_old_logs(days=RETENTION_DAYS):
        """Delete finished logs older than `days`. Running rows are never touched."""
        cutoff = add_days(now_datetime(), -int(days))
        table = frappe.qb.DocType("CRM Cron Log")
        frappe.qb.from_(table).delete().where(
            (table.creation < cutoff) & (table.status != "Running")
        ).run()
