# The numbers behind the Tender CRM main dashboard: active clients, active
# leads, hours billed, and a per-client billing-hours chart — all filtered by a
# number of days, a territory and a user.
#
# crm.api.dashboard.get_dashboard is vendor-owned and is built around deals and
# a stored widget layout; it has no territory filter, no client status and no
# notion of Flexi hours, so it stays untouched and this is a separate endpoint
# the dashboard page reads instead (same call crm_overrides/todo.py and
# api/feed.py made about their vendor equivalents).
#
# DEFINITIONS (one place to change them):
#
#   * Active client — CRM Organization whose Tender Client Status is in
#     ACTIVE_CLIENT_STATUSES. Measured on this site: 27 "Active Client" and 2
#     "New client - active" of ~740.
#   * Active lead — CRM Lead whose CRM Lead Status has a `type` of Open or
#     Ongoing (not Won/Lost), so it follows whatever statuses the pipeline
#     defines rather than a hard-coded list of names.
#   * User — the person who *owns* the record: `lead_owner` on a lead,
#     `tsi_account_owner` on a client.
#   * Billing hours — Flexi Hours rows (tsiconnect) recorded against a Project
#     Account's `account` + `project`, rolled up to that account's client.
#     Same activity filter as api/project_account_timesheet.py.
#
# PERMISSION: clients and leads come from frappe.get_list, so crm's org_hierarchy
# condition and User Permissions apply exactly as they do on the list views. The
# hours query then only ever runs for the client names that pass that filter.
# Sales roles cannot read Flexi Timesheet, so it is read directly — as
# project_account_timesheet.py does — and only client names and summed hours
# leave this function.

import frappe
from frappe import _
from frappe.utils import add_days, cint, flt, getdate, nowdate

from tender_crm.api.project_account_timesheet import COUNTED_ACTIVITIES

ACTIVE_CLIENT_STATUSES = ("Active Client", "New client - active")
ACTIVE_LEAD_STATUS_TYPES = ("Open", "Ongoing")

DEFAULT_DAYS = 30
MAX_DAYS = 366

# Bars on the chart. The rest are folded into the total, not dropped silently:
# `other_clients` / `other_hours` say what was left out.
CHART_LIMIT = 15


@frappe.whitelist()
def get_dashboard_summary(
	days: int | None = None, territory: str | None = None, user: str | None = None
) -> dict:
	"""Tiles and chart data for the dashboard, for the last `days` days.

	`territory` and `user` are optional narrowing filters; empty means
	everyone. Returns `{filters, active_clients, active_leads, total_hours,
	billing_hours: [{client, hours}], other_clients, other_hours}`.
	"""
	days = min(max(cint(days) or DEFAULT_DAYS, 1), MAX_DAYS)
	to_date = getdate(nowdate())
	from_date = getdate(add_days(to_date, -days))

	client_filters = {"tsi_client_status": ["in", ACTIVE_CLIENT_STATUSES]}
	lead_filters = {"status": ["in", _active_lead_statuses()]}
	if territory:
		client_filters["territory"] = territory
		lead_filters["territory"] = territory
	if user:
		client_filters["tsi_account_owner"] = user
		lead_filters["lead_owner"] = user

	clients = frappe.get_list("CRM Organization", filters=client_filters, pluck="name", limit_page_length=0)
	lead_count = len(
		frappe.get_list("CRM Lead", filters=lead_filters, pluck="name", limit_page_length=0)
	)

	# Hours are shown for the clients the filters select, active or not: a client
	# that stopped being "active" last week still billed hours inside the window.
	hours_filters = {}
	if territory:
		hours_filters["territory"] = territory
	if user:
		hours_filters["tsi_account_owner"] = user
	hours_clients = frappe.get_list(
		"CRM Organization", filters=hours_filters, pluck="name", limit_page_length=0
	)
	hours = _billing_hours(hours_clients, from_date, to_date)

	shown = hours[:CHART_LIMIT]
	rest = hours[CHART_LIMIT:]
	return {
		"filters": {
			"days": days,
			"from_date": str(from_date),
			"to_date": str(to_date),
			"territory": territory or None,
			"user": user or None,
		},
		"active_clients": len(clients),
		"active_leads": lead_count,
		"total_hours": flt(sum(r["hours"] for r in hours), 2),
		"billing_hours": shown,
		"other_clients": len(rest),
		"other_hours": flt(sum(r["hours"] for r in rest), 2),
	}


@frappe.whitelist()
def get_filter_options() -> dict:
	"""Territories and users the dashboard filters offer.

	Territories via get_list so a user is only offered ones they can read.
	Users are the people who own leads or clients — the filter's meaning.
	"""
	territories = frappe.get_list("CRM Territory", pluck="name", order_by="name asc", limit_page_length=0)
	owners = set(
		frappe.get_all("CRM Lead", filters={"lead_owner": ["is", "set"]}, pluck="lead_owner", distinct=True)
	) | set(
		frappe.get_all(
			"CRM Organization",
			filters={"tsi_account_owner": ["is", "set"]},
			pluck="tsi_account_owner",
			distinct=True,
		)
	)
	users = (
		frappe.get_all(
			"User",
			filters={"name": ["in", list(owners)], "enabled": 1},
			fields=["name", "full_name"],
			order_by="full_name asc",
		)
		if owners
		else []
	)
	return {"territories": territories, "users": users}


def _active_lead_statuses() -> list[str]:
	"""Names of the CRM Lead Statuses that are still being worked."""
	return frappe.get_all(
		"CRM Lead Status", filters={"type": ["in", ACTIVE_LEAD_STATUS_TYPES]}, pluck="name"
	) or [""]


def _billing_hours(clients: list[str], from_date, to_date) -> list[dict]:
	"""Hours per client between two dates, most hours first.

	Flexi Hours carries a Customer (`company`) and a free-text `project`; a
	Project Account ties that pair to its CRM Organization, which is how hours
	reach a client. A client with no hours in the window is omitted.
	"""
	if not clients:
		return []
	rows = frappe.db.sql(
		"""
		SELECT pa.organization AS client, SUM(fh.hours) AS hours
		FROM `tabFlexi Timesheet` ts
		INNER JOIN `tabFlexi Hours` fh
			ON fh.parent = ts.name AND fh.parenttype = 'Flexi Timesheet'
		INNER JOIN `tabProject Account` pa
			ON pa.account = fh.company AND pa.project = fh.project
		WHERE pa.organization IN %(clients)s
			AND fh.activity IN %(activities)s
			AND ts.date BETWEEN %(from_date)s AND %(to_date)s
		GROUP BY pa.organization
		HAVING SUM(fh.hours) > 0
		ORDER BY hours DESC, client
		""",
		{
			"clients": clients,
			"activities": COUNTED_ACTIVITIES,
			"from_date": from_date,
			"to_date": to_date,
		},
		as_dict=True,
	)
	return [{"client": r.client, "hours": flt(r.hours, 2)} for r in rows]
