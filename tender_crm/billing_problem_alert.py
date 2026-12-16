# Cron job: email the people tied to a client when its status becomes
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
# Recipients per client: its Account Owner and Follow-up Owner, every enabled CRM
# user whose assigned territory covers the client's territory (their own, or an
# ancestor), and the developers listed on the client.

import frappe
from frappe.utils import escape_html, get_url

STATUS = "Billing Problem - Stop Work"
SNAPSHOT = "Client Status Snapshot"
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
    emailed, no_recipients, failed = [], [], []
    for client in entered:
        try:
            recipients = _recipients(client)
            if not recipients:
                no_recipients.append(client.name)
                print(f"{client.name}: no recipients with an email address")
                continue
            _send(client, recipients, snapshot.get(client.name))
            emailed.append(client.name)
            print(f"{client.name}: queued for {len(recipients)} recipients")
        except Exception:
            # Left out of the snapshot below, so the next run retries it.
            failed.append(client.name)
            print(f"{client.name}: FAILED\n{frappe.get_traceback()}")

    _record(clients, snapshot, skip=set(failed))
    return {
        "processed": len(entered),
        "emailed": emailed,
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
    developers = frappe.get_all(
        "TSI Client Developer",
        filters={"parent": client.name, "parenttype": "CRM Organization"},
        fields=["developer", "email"],
    )
    users |= {d.developer for d in developers}

    emails = {
        e.strip().lower()
        for e in frappe.get_all(
            "User", filters={"name": ("in", [u for u in users if u]), "enabled": 1}, pluck="email"
        )
        if e
    }
    # A developer row may carry an address for someone with no enabled User.
    emails |= {d.email.strip().lower() for d in developers if d.email}
    return sorted(emails)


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
