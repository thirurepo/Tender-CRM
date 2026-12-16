# Cron job: keep a client's Active / Inactive status in step with billing hours on
# the last working day. Registered in cron_registry.py.
#
# Rules, checked against the Flexi Timesheet of the last working day:
#   * "Inactive Client" with counted hours  -> "Active Client"
#   * "Active Client" with no counted hours -> "Inactive Client"
# Every change leaves a comment on the client so the timeline says why.
#
# Last working day = the most recent day before today that is not in the holiday
# list for that day's year (company default list family, e.g. "PY - 2026"; it
# marks the weekly offs as well as public holidays). If no list exists for a year,
# Saturday and Sunday are treated as off. Walking back by list, not by "yesterday",
# is what stops a Monday run from judging clients on a Sunday nobody works.
#
# Scope is deliberately narrow: only those two statuses are touched. Lost, Cool,
# Cold, "Billing Problem - Stop Work", "Client requests stop work", "New client -
# no work done yet" and "New client - active" are decisions a person made or states
# with their own handling; an hours check must not overwrite them.
#
# Safety net: if nobody at all logged counted hours on the last working day (sync
# outage, unlisted holiday) the run is skipped, so one bad day cannot mark every
# active client Inactive.
#
# The status is written with db.set_value, not doc.save(): legacy clients can
# fail validation on unrelated mandatory fields (e.g. territory), and a status
# sync must not be blocked by that.

import frappe
from frappe.utils import add_days, escape_html, getdate, today

from tender_crm.api.project_account_timesheet import COUNTED_ACTIVITIES

ACTIVE = "Active Client"
INACTIVE = "Inactive Client"
# Longest run of consecutive off days we will walk back over before giving up.
MAX_LOOKBACK_DAYS = 14


def cron_client_status_active_to_inactive():
    """Scheduler job. Returns counts for CRM Cron Log; see module docstring."""
    if not (frappe.db.table_exists("Flexi Timesheet") and frappe.db.table_exists("Flexi Hours")):
        return {"processed": 0, "skipped": "Flexi Timesheet not installed"}

    day = _last_working_day()
    if not day:
        return {"processed": 0, "skipped": "No working day found in the last two weeks"}
    if not _any_hours_logged(day):
        print(f"No counted hours logged by anyone on {day}; skipping.")
        return {"processed": 0, "skipped": f"No hours logged on {day}"}

    billed = _billed_clients(day)
    clients = frappe.get_all(
        "CRM Organization",
        filters={"tsi_client_status": ("in", (ACTIVE, INACTIVE))},
        fields=["name", "tsi_client_status"],
    )
    activated, deactivated, failed = [], [], []
    for client in clients:
        has_hours = client.name in billed
        if has_hours == (client.tsi_client_status == ACTIVE):
            continue  # already correct
        new_status = ACTIVE if has_hours else INACTIVE
        try:
            _change_status(client, new_status, day, has_hours)
            (activated if has_hours else deactivated).append(client.name)
        except Exception:
            failed.append(client.name)
            print(f"{client.name}: FAILED\n{frappe.get_traceback()}")

    print(f"{day}: {len(activated)} marked active, {len(deactivated)} marked inactive.")
    return {
        "processed": len(activated) + len(deactivated),
        "date": str(day),
        "activated": activated,
        "deactivated": deactivated,
        "failed": failed,
    }


def _last_working_day():
    """Most recent day before today that is not a holiday or weekly off."""
    holidays = {}  # year -> set of off dates, loaded once per year
    day = getdate(add_days(today(), -1))
    for _ in range(MAX_LOOKBACK_DAYS):
        if day.year not in holidays:
            holidays[day.year] = _off_days(day.year)
        off = holidays[day.year]
        if (day in off) if off is not None else day.weekday() >= 5:
            day = getdate(add_days(day, -1))
            continue
        return day
    return None


def _off_days(year):
    """Set of off dates from the year's holiday list, or None when there is none."""
    name = _holiday_list_for(year)
    if not name:
        return None
    return set(frappe.get_all("Holiday", filters={"parent": name}, pluck="holiday_date"))


def _holiday_list_for(year):
    """The default company's holiday list family, resolved to `year`.

    The default is e.g. "PY - 2026"; the same prefix with another year ("PY - 2025")
    is that year's list. Used so the walk back over New Year picks the right list.
    """
    default = frappe.db.get_value(
        "Company", frappe.defaults.get_global_default("company"), "default_holiday_list"
    ) or frappe.db.get_value("Company", {}, "default_holiday_list")
    if not default:
        return None
    candidate = f"{default.rsplit(' - ', 1)[0]} - {year}"
    return candidate if frappe.db.exists("Holiday List", candidate) else None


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
