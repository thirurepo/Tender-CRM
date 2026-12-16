# Cron job: email, and notify via Teams, the people tied to a client when its status becomes
# "Billing Problem - Stop Work". Registered in cron_registry.py.
#
# "Became" is detected by comparison, not by an event: CRM Organization keeps no
# status history (track_changes is off), so each run compares every client's
# current status with the one it recorded last time (Client Status Snapshot). A
# client is alerted once per entry into the status; if it leaves and later comes
# back, that is a new alert.
#
# FIRST RUN IS A BASELINE. Clients already in the status when the job is first
# switched on are recorded and *not* emailed, otherwise the first run would mail
# every existing billing-problem client's whole team at once.
#
# Each recipient also gets a Notification Log entry (the bell in the desk/CRM).
# tsiconnect's Teams interceptor mirrors every Notification Log to Teams, so that
# entry is what delivers the Teams message — this app talks to Teams not at all,
# and keeps its no-tsiconnect-imports rule. Needs MS365 Integration > "Send Teams
# for System notifications" on, which it is. The Teams copy goes out the moment
# the entry is inserted, so the job runs every minute to make the alert prompt.
#
# Recipients per client: its Account Owner and Follow-up Owner, every enabled CRM
# user whose assigned territory covers the client's territory (their own, or an
# ancestor), and the developers listed on the client.

import frappe
from frappe.utils import add_days, escape_html, get_url, today

from tender_crm.api.project_account_timesheet import COUNTED_ACTIVITIES

STATUS = "Billing Problem - Stop Work"
SNAPSHOT = "Client Status Snapshot"
# A developer who last logged hours on the client longer ago than this is no
# longer working on it, so is not told. Moved off a project, left the company, etc.
DEVELOPER_WINDOW_DAYS = 90
CRM_ROLES = ("CRM User", "CRM Manager", "Sales User", "Sales Manager")


def cron_billing_problem_client_email():
    """Scheduler job. Returns counts for CRM Cron Log; see module docstring."""
    clients = frappe.get_all(
        "CRM Organization",
        fields=["name", "tsi_client_status", "tsi_account_owner", "tsi_follow_up_owner", "territory"],
    )
    snapshot = dict(frappe.db.sql(f"select client, status from `tab{SNAPSHOT}`"))

    if not snapshot:
        _record(clients, snapshot)
        print(f"Baseline recorded for {len(clients)} clients; no emails sent.")
        return {"processed": 0, "baseline": len(clients)}

    entered = [
        c for c in clients if c.tsi_client_status == STATUS and snapshot.get(c.name) != STATUS
    ]
    emailed, no_recipients, failed, notified = [], [], [], 0
    for client in entered:
        try:
            recipients, users = _recipients(client)
            if not recipients:
                no_recipients.append(client.name)
                print(f"{client.name}: no recipients with an email address")
                continue
            previous = snapshot.get(client.name)
            _send(client, recipients, previous)
            notified += _notify(client, users, previous)
            emailed.append(client.name)
            print(f"{client.name}: email to {len(recipients)}, Teams/bell to {len(users)} users")
        except Exception:
            # Left out of the snapshot below, so the next run retries it.
            failed.append(client.name)
            print(f"{client.name}: FAILED\n{frappe.get_traceback()}")

    _record(clients, snapshot, skip=set(failed))
    return {
        "processed": len(entered),
        "emailed": emailed,
        "notifications_written": notified,
        "no_recipients": no_recipients,
        "failed": failed,
    }


def _record(clients, snapshot, skip=()):
    """Bring the snapshot in line with the clients' current status."""
    current = {c.name: c.tsi_client_status or "" for c in clients}
    for name, status in current.items():
        if name in skip or snapshot.get(name) == status:
            continue
        if name in snapshot:
            frappe.db.set_value(SNAPSHOT, name, "status", status, update_modified=False)
        else:
            frappe.get_doc({"doctype": SNAPSHOT, "client": name, "status": status}).insert(
                ignore_permissions=True
            )
    for gone in set(snapshot) - set(current):  # client deleted since last run
        frappe.delete_doc(SNAPSHOT, gone, ignore_permissions=True, force=True)


def _recipients(client):
    users = {client.tsi_account_owner, client.tsi_follow_up_owner}
    users |= _territory_members(client.territory)
    users |= set(
        frappe.get_all(
            "TSI Client Developer",
            filters={"parent": client.name, "parenttype": "CRM Organization"},
            pluck="developer",
        )
    )
    users |= _timesheet_developers(client.name)

    enabled = frappe.get_all(
        "User",
        filters={"name": ("in", [u for u in users if u]), "enabled": 1},
        fields=["name", "email"],
    )
    emails = {u.email.strip().lower() for u in enabled if u.email}
    return sorted(emails), sorted(u.name for u in enabled)


def _timesheet_developers(client_name):
    """User ids of active staff who recently logged hours on the client's accounts.

    Client -> Project Account -> Flexi Hours (matched on account + project, as in
    project_account_hours.py) -> Flexi Timesheet -> Employee / Gig Resource ->
    user. Support Resources have no user, so they cannot be notified.
    """
    people = frappe.db.sql(
        """
        SELECT DISTINCT ts.employee_doctype, ts.employee
        FROM `tabProject Account` pa
        INNER JOIN `tabFlexi Hours` fh ON fh.company = pa.account AND fh.project = pa.project
        INNER JOIN `tabFlexi Timesheet` ts ON ts.name = fh.parent AND fh.parenttype = 'Flexi Timesheet'
        WHERE pa.organization = %(client)s
          AND fh.activity IN %(activities)s
          AND ts.date >= %(since)s
          AND ts.employee_doctype IN ('Employee', 'Gig Resource')
        """,
        {
            "client": client_name,
            "activities": COUNTED_ACTIVITIES,
            "since": add_days(today(), -DEVELOPER_WINDOW_DAYS),
        },
    )
    users = set()
    for doctype in ("Employee", "Gig Resource"):
        names = [name for dt, name in people if dt == doctype]
        if names:
            users |= set(
                frappe.get_all(
                    doctype, filters={"name": ("in", names), "status": "Active"}, pluck="user_id"
                )
            )
    return users


def _territory_members(territory):
    """Enabled CRM users assigned the client's territory or one above it."""
    if not territory:
        return set()
    parents = dict(frappe.db.sql("select name, parent_crm_territory from `tabCRM Territory`"))
    chain, node = [], territory
    while node and node not in chain:
        chain.append(node)
        node = parents.get(node)
    assigned = set(
        frappe.get_all(
            "User Permission", filters={"allow": "CRM Territory", "for_value": ("in", chain)}, pluck="user"
        )
    )
    if not assigned:
        return set()
    return set(
        frappe.get_all(
            "Has Role",
            filters={"role": ("in", CRM_ROLES), "parenttype": "User", "parent": ("in", list(assigned))},
            pluck="parent",
        )
    )


def _notify(client, users, previous_status):
    """Write one Notification Log per user; tsiconnect forwards each to Teams.

    One user failing must not stop the rest, so each insert is guarded.
    """
    link = get_url(f"/tsi-crm/organizations/{client.name}")
    written = 0
    for user in users:
        try:
            frappe.get_doc(
                {
                    "doctype": "Notification Log",
                    "for_user": user,
                    "from_user": "Administrator",
                    "type": "Alert",
                    "document_type": "CRM Organization",
                    "document_name": client.name,
                    "subject": f"Billing problem – stop work: {escape_html(client.name)}",
                    "email_content": (
                        f"{escape_html(client.name)} is now <b>{STATUS}</b>. "
                        f'Pause work until resolved. <a href="{link}">Open client</a>'
                    ),
                    "link": link,
                }
            ).insert(ignore_permissions=True)
            written += 1
        except Exception:
            frappe.log_error(frappe.get_traceback(), f"Billing alert notification for {user}"[:140])
    return written


def _send(client, recipients, previous_status):
    link = get_url(f"/tsi-crm/organizations/{client.name}")
    was = escape_html(previous_status) if previous_status else "none recorded"
    frappe.sendmail(
        recipients=recipients,
        subject=f"Billing problem – stop work: {client.name}",
        message=(
            f"<p>The client <b>{escape_html(client.name)}</b> has been moved to "
            f"<b>{STATUS}</b> (previously: {was}).</p>"
            f"<p>Please do not continue work for this client until the billing issue is resolved.</p>"
            f'<p><a href="{link}">Open the client in Tender CRM</a></p>'
        ),
        reference_doctype="CRM Organization",
        reference_name=client.name,
    )
