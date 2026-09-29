# The Follow-ups dashboard — leads and clients together, answering three
# questions so nothing the team is working gets forgotten:
#
#   1. What are we actively tracking?
#        Leads:   available ones (lead_dashboard.AVAILABLE_TYPES, not converted).
#        Clients: those whose Tender Client Status has Track Follow-ups ticked
#                 (seeded for the working and at-risk statuses; see
#                 setup.TRACKED_CLIENT_STATUSES).
#   2. Who owns the next follow-up?
#        tsi_follow_up_owner when set (a follow-up handed to someone else),
#        otherwise the record's owner — lead_owner / tsi_account_owner.
#        Administrator counts as nobody: 144 legacy clients are "owned" by it
#        only because the import ran as it.
#   3. When does a manager need to step in?
#        When a follow-up is Tender CRM Settings.follow_up_escalation_days
#        (default 3) or more days past its date.
#
# Scope: System Manager, Sales Manager and TSI CRM Global Access get the team
# view (every record they can read, an owner filter, escalations and the
# per-owner table). Everyone else gets "my follow-ups": records whose effective
# follow-up owner is them. Either way the records come from frappe.get_list, so
# crm's permission rules are the outer boundary (api/README.md).

import frappe
from frappe.utils import cint, date_diff, getdate, nowdate

from tender_crm.api.activity import last_contacted
from tender_crm.api.lead_dashboard import AVAILABLE_TYPES

DEFAULT_ESCALATION_DAYS = 3
LIST_LIMIT = 50
TEAM_ROLES = {"System Manager", "Sales Manager", "TSI CRM Global Access"}

# Owner values that mean nobody is actually responsible.
NO_OWNER = {None, "", "Administrator", "Guest"}

# The owner filter's value for "records with no owner" — a real user can never
# be called this.
UNOWNED = "__unowned__"


@frappe.whitelist()
def get_follow_up_dashboard(owner: str | None = None, record_type: str | None = None) -> dict:
	"""Return the Follow-ups dashboard for the session user.

	`record_type` is "lead", "client" or empty for both. `owner` narrows the
	team view to one follow-up owner (or UNOWNED); it is ignored outside the
	team view, where the owner is always the session user.
	"""
	today = getdate(nowdate())
	team = is_team_viewer()
	escalation_days = _escalation_days()

	items = []
	if record_type in (None, "", "lead"):
		items += _tracked_leads()
	if record_type in (None, "", "client"):
		items += _tracked_clients()

	if not team:
		items = [i for i in items if i.owner == frappe.session.user]
	elif owner == UNOWNED:
		items = [i for i in items if i.owner is None]
	elif owner:
		items = [i for i in items if i.owner == owner]

	for item in items:
		item.days_overdue = date_diff(today, item.follow_up) if item.follow_up and item.follow_up < today else 0
		item.escalated = bool(item.follow_up) and item.days_overdue >= escalation_days

	buckets = _buckets(items, today)
	escalations = sorted((i for i in items if i.escalated), key=lambda i: -i.days_overdue)

	return {
		"scope": "team" if team else "mine",
		"as_of": today,
		"escalation_days": escalation_days,
		"kpis": {
			"tracked": len(items),
			"tracked_leads": sum(1 for i in items if i.type == "lead"),
			"tracked_clients": sum(1 for i in items if i.type == "client"),
			"escalated": len(escalations),
			"overdue": buckets["overdue"]["count"],
			"due_today": buckets["today"]["count"],
			"week": buckets["week"]["count"],
			"not_set": buckets["not_set"]["count"],
			"unowned": sum(1 for i in items if i.owner is None),
		},
		"escalations": [_row(i) for i in escalations[:LIST_LIMIT]] if team else None,
		"follow_ups": buckets,
		"by_owner": _by_owner(items, today) if team else None,
	}


def is_team_viewer():
	"""True for the roles that see every tracked record, not just their own."""
	return frappe.session.user == "Administrator" or bool(TEAM_ROLES & set(frappe.get_roles()))


def _escalation_days():
	"""Tender CRM Settings.follow_up_escalation_days, or the default when unset.

	Same reasoning as lead_dashboard._neglect_days: a settings single saved
	before the field existed reads back 0, which means "not configured".
	"""
	if not frappe.get_meta("Tender CRM Settings").has_field("follow_up_escalation_days"):
		return DEFAULT_ESCALATION_DAYS
	return (
		cint(frappe.db.get_single_value("Tender CRM Settings", "follow_up_escalation_days"))
		or DEFAULT_ESCALATION_DAYS
	)


def _tracked_leads():
	"""Available leads, shaped as follow-up items."""
	statuses = frappe.get_all(
		"CRM Lead Status", filters={"type": ["in", AVAILABLE_TYPES]}, pluck="name"
	)
	if not statuses:
		return []

	leads = frappe.get_list(
		"CRM Lead",
		filters={"converted": 0, "status": ["in", statuses]},
		fields=[
			"name",
			"lead_name",
			"organization",
			"status",
			"lead_owner",
			"tsi_next_follow_up",
			"tsi_follow_up_note",
			"tsi_follow_up_owner",
			"tsi_added_date",
			"tsi_last_status_change",
			"creation",
		],
		limit_page_length=0,
	)
	touched = last_contacted("CRM Lead", {lead.name for lead in leads})

	items = []
	for lead in leads:
		contacted = touched.get(lead.name)
		if lead.tsi_last_status_change:
			legacy = getdate(lead.tsi_last_status_change)
			contacted = max(contacted, legacy) if contacted else legacy
		items.append(
			_item(
				type="lead",
				doctype="CRM Lead",
				name=lead.name,
				title=lead.lead_name or lead.name,
				subtitle=lead.organization,
				status=lead.status,
				record_owner=lead.lead_owner,
				follow_up_owner=lead.tsi_follow_up_owner,
				follow_up=lead.tsi_next_follow_up,
				note=lead.tsi_follow_up_note,
				added=lead.tsi_added_date or lead.creation,
				last_contacted=contacted,
				route={"name": "Lead", "params": {"leadId": lead.name}},
			)
		)
	return items


def _tracked_clients():
	"""Clients in a tracked status, shaped as follow-up items.

	A client's last contact includes the lead it was converted from: that is
	where the legacy CRM's client history lives (no imported client has a
	comment of its own), and it is what the Client page's own timeline merges
	in too (api/client_activities.py). Only the date is taken from the lead.
	"""
	meta = frappe.get_meta("Tender Client Status")
	if not meta.has_field("track_follow_ups"):
		return []
	statuses = frappe.get_all("Tender Client Status", filters={"track_follow_ups": 1}, pluck="name")
	if not statuses:
		return []

	clients = frappe.get_list(
		"CRM Organization",
		filters={"tsi_client_status": ["in", statuses]},
		fields=[
			"name",
			"tsi_client_status",
			"tsi_account_owner",
			"tsi_next_follow_up",
			"tsi_follow_up_note",
			"tsi_follow_up_owner",
			"tsi_converted_from_lead",
			"tsi_added_date",
			"creation",
		],
		limit_page_length=0,
	)
	touched = last_contacted("CRM Organization", {c.name for c in clients})
	source_leads = {c.tsi_converted_from_lead for c in clients if c.tsi_converted_from_lead}
	lead_touched = last_contacted("CRM Lead", source_leads) if source_leads else {}

	items = []
	for client in clients:
		dates = [touched.get(client.name), lead_touched.get(client.tsi_converted_from_lead)]
		dates = [d for d in dates if d]
		items.append(
			_item(
				type="client",
				doctype="CRM Organization",
				name=client.name,
				title=client.name,
				subtitle=None,
				status=client.tsi_client_status,
				record_owner=client.tsi_account_owner,
				follow_up_owner=client.tsi_follow_up_owner,
				follow_up=client.tsi_next_follow_up,
				note=client.tsi_follow_up_note,
				added=client.tsi_added_date or client.creation,
				last_contacted=max(dates) if dates else None,
				route={"name": "Organization", "params": {"organizationId": client.name}},
			)
		)
	return items


def _item(**fields):
	"""One tracked lead or client, with the effective follow-up owner resolved."""
	item = frappe._dict(fields)
	item.follow_up = getdate(item.follow_up) if item.follow_up else None
	item.added = getdate(item.added)
	owner = item.follow_up_owner or item.record_owner
	item.owner = None if owner in NO_OWNER else owner
	# Handed to someone other than the record's owner — worth showing, since
	# the person who owns the account is not the one expected to call.
	item.delegated = bool(item.follow_up_owner) and item.follow_up_owner != item.record_owner
	return item


def _buckets(items, today):
	"""Overdue / today / next 7 days / later / not scheduled.

	Overdue is ordered longest-waiting first; the upcoming buckets soonest
	first; "not scheduled" stalest first (last contact, else date added), so
	the record most at risk of being forgotten is always at the top.
	"""
	week_end = frappe.utils.add_days(today, 7)
	groups = {"overdue": [], "today": [], "week": [], "later": [], "not_set": []}
	for item in items:
		if not item.follow_up:
			groups["not_set"].append(item)
		elif item.follow_up < today:
			groups["overdue"].append(item)
		elif item.follow_up == today:
			groups["today"].append(item)
		elif item.follow_up <= week_end:
			groups["week"].append(item)
		else:
			groups["later"].append(item)

	for key in ("overdue", "week", "later"):
		groups[key].sort(key=lambda i: i.follow_up)
	groups["today"].sort(key=lambda i: i.title.lower())
	groups["not_set"].sort(key=lambda i: i.last_contacted or i.added)

	return {
		key: {"count": len(rows), "rows": [_row(i) for i in rows[:LIST_LIMIT]]}
		for key, rows in groups.items()
	}


def _by_owner(items, today):
	"""Per follow-up owner: what they carry, and how much of it has slipped.

	Records with no owner are their own row (owner None), sorted last — they
	are the ones nobody will pick up on their own.
	"""
	week_end = frappe.utils.add_days(today, 7)
	rows = {}
	for item in items:
		row = rows.setdefault(
			item.owner,
			{
				"owner": item.owner,
				"tracked": 0,
				"leads": 0,
				"clients": 0,
				"escalated": 0,
				"overdue": 0,
				"due_today": 0,
				"week": 0,
				"not_set": 0,
			},
		)
		row["tracked"] += 1
		row["leads" if item.type == "lead" else "clients"] += 1
		row["escalated"] += int(item.escalated)
		if not item.follow_up:
			row["not_set"] += 1
		elif item.follow_up < today:
			row["overdue"] += 1
		elif item.follow_up == today:
			row["due_today"] += 1
		elif item.follow_up <= week_end:
			row["week"] += 1

	return sorted(
		rows.values(), key=lambda r: (r["owner"] is None, -r["escalated"], -r["overdue"], -r["tracked"])
	)


def _row(item):
	"""The shape every list on the page renders."""
	return {
		"type": item.type,
		"doctype": item.doctype,
		"name": item.name,
		"title": item.title,
		"subtitle": item.subtitle,
		"status": item.status,
		"owner": item.owner,
		"record_owner": None if item.record_owner in NO_OWNER else item.record_owner,
		"delegated": item.delegated,
		"follow_up": item.follow_up,
		"note": item.note,
		"days_overdue": item.days_overdue,
		"escalated": item.escalated,
		"last_contacted": item.last_contacted,
		"route": item.route,
	}
