# A CRM background job the scheduler runs on a schedule an administrator controls.
#
# The jobs themselves are hard-coded in tender_crm/cron_registry.py; this doctype
# holds what is meant to be changed without a deploy — enabled or not, and when —
# plus a summary of the last run. Full history is in CRM Cron Log. Running is
# done by tender_crm/cron_runner.py.

import frappe
from frappe import _
from frappe.model.document import Document

from tender_crm import cron_runner


class CRMCronJob(Document):
    def validate(self):
        # Only registered methods may be scheduled: this doctype is editable from
        # the UI, so a free-text method would be remote code execution for anyone
        # with write access.
        from tender_crm.cron_registry import JOBS

        if self.method not in {job["method"] for job in JOBS}:
            frappe.throw(
                _("{0} is not a registered CRM job. Add it to tender_crm/cron_registry.py first.").format(
                    self.method
                )
            )
        cron_runner.apply_schedule(self)


@frappe.whitelist()
def run_now(job_name):
    """Queue an immediate run of one job, whether or not it is enabled."""
    frappe.has_permission("CRM Cron Job", "write", job_name, throw=True)
    cron_runner.enqueue_job(job_name, trigger="Manual")
    return True
