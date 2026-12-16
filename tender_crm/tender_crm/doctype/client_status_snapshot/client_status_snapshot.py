# Bookkeeping for the Billing Problem alert (tender_crm/billing_problem_alert.py):
# each client's status as of the last time the job looked, so the next run can see
# what changed. Frappe keeps no status history on CRM Organization (track_changes
# is off), so the job has to remember for itself.

from frappe.model.document import Document


class ClientStatusSnapshot(Document):
    pass
