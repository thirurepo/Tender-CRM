# Cron job: keep a client's Active / Inactive status in step with yesterday's billing hours.
# Registered in cron_registry.py.
#
# Rule: look at the previous day's Flexi Timesheet. A client with counted hours on
# any of its Project Accounts is "Active Client"; one with none becomes
# "Inactive Client". Every change leaves a comment on the client so the timeline
# explains why the status moved.
#
# Scope is deliberately narrow. Only clients currently in one of ACTIVE_STATUSES
# or INACTIVE_STATUS are considered. Lost, Cool, Cold, "Billing Problem - Stop
# Work", "Client requests stop work" and "New client - no work done yet" are
# decisions a person made (or states with their own alerts); an hours check must
# not overwrite them. "New client - active" with hours is left alone rather than
# renamed to "Active Client" — it is already active.
#
# No-work days: if nobody logged any counted hours yesterday (weekend, public
# holiday, timesheet sync down) the run is skipped. Otherwise every active client
# would be marked Inactive on Monday morning and flipped back on Tuesday.
#
# The status is written with db.set_value, not doc.save(): legacy clients can
# fail validation on unrelated mandatory fields (e.g. territory), and a status
# sync must not be blocked by that.

import frappe
from frappe.utils import add_days, escape_html, today

from tender_crm.api.project_account_timesheet import COUNTED_ACTIVITIES

ACTIVE = "Active Client"
INACTIVE_STATUS = "Inactive Client"
# Statuses that already mean "active"; they are kept as-is when hours exist.
ACTIVE_STATUSES = (ACTIVE, "New client - active")


def cron_client_status_active_to_inactive():
    """Scheduler job. Returns counts for CRM Cron Log; see module docstring."""
    if not (frappe.db.table_exists("Flexi Timesheet") and frappe.db.table_exists("Flexi Hours")):
        return {"processed": 0, "skipped": "Flexi Timesheet not installed"}

    day = add_days(today(), -1)
    billed = _billed_clients(day)
    if not _any_hours_logged(day):
        print(f"No counted hours logged by anyone on {day}; skipping.")
        return {"processed": 0, "skipped": f"No hours logged on {day}"}

    clients = frappe.get_all(
        "CRM Organization",
        filters={"tsi_client_status": ("in", (*ACTIVE_STATUSES, INACTIVE_STATUS))},
        fields=["name", "tsi_client_status"],
    )
    activated, deactivated, failed = [], [], []
    for client in clients:
        has_hours = client.name in billed
        is_active = client.tsi_client_status in ACTIVE_STATUSES
        if has_hours == is_active:
            continue  # already correct
        new_status = ACTIVE if has_hours else INACTIVE_STATUS
        try:
            _change_status(client, new_status, day, has_hours)
            (activated if has_hours else deactivated).append(client.name)
        except Exception:
            failed.append(client.name)
            print(f"{client.name}: FAILED\n{frappe.get_traceback()}")

    print(f"{day}: {len(activated)} marked active, {len(deactivated)} marked inactive.")
    return {
        "processed": len(activated) + len(deactivated),
        "date": day,
        "activated": activated,
        "deactivated": deactivated,
        "failed": failed,
    }


def _billed_clients(day):
    """Names of clients with counted hours on `day`.

    Client -> Project Account -> Flexi Hours (matched on account + project, as in
    project_account_hours.py) -> Flexi Timesheet dated `day`.
    """
    return set(
        frappe.db.sql_list(
            """
            SELECT DISTINCT pa.organization
            FROM `tabProject Account` pa
            INNER JOIN `tabFlexi Hours` fh ON fh.company = pa.account AND fh.project = pa.project
            INNER JOIN `tabFlexi Timesheet` ts ON ts.name = fh.parent AND fh.parenttype = 'Flexi Timesheet'
            WHERE ts.date = %(day)s AND fh.activity IN %(activities)s AND fh.hours > 0
              AND IFNULL(pa.organization, '') != ''
            """,
            {"day": day, "activities": COUNTED_ACTIVITIES},
        )
    )


def _any_hours_logged(day):
    return bool(
        frappe.db.sql(
            """
            SELECT 1 FROM `tabFlexi Hours` fh
            INNER JOIN `tabFlexi Timesheet` ts ON ts.name = fh.parent AND fh.parenttype = 'Flexi Timesheet'
            WHERE ts.date = %(day)s AND fh.activity IN %(activities)s AND fh.hours > 0 LIMIT 1
            """,
            {"day": day, "activities": COUNTED_ACTIVITIES},
        )
    )


def _change_status(client, new_status, day, has_hours):
    frappe.db.set_value("CRM Organization", client.name, "tsi_client_status", new_status)
    reason = (
        f"billing hours were logged on {day}"
        if has_hours
        else f"no billing hours were logged on {day}"
    )
    frappe.get_doc("CRM Organization", client.name).add_comment(
        "Comment",
        f"Client status changed automatically from <b>{escape_html(client.tsi_client_status)}</b> "
        f"to <b>{new_status}</b>: {reason} in the Flexi Timesheet.",
    )
