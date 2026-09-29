# The Leads dashboard — one read endpoint behind the sidebar's Dashboard → Leads
# page (frontend/src/pages/LeadsDashboard.vue).
#
# crm's own dashboard (crm.api.dashboard) is built around deals and forecast
# revenue. What a salesperson working leads needs to see is different, and none
# of it exists upstream: how many leads are still workable, which follow-ups are
# due or overdue, what was touched today, and what has been left to go cold.
#
# Every definition the page shows lives in this module and nowhere else, so the
# numbers on the tiles and the rows in the lists cannot drift apart:
#
#   * AVAILABLE — not converted, and a status whose `type` is Open or Ongoing.
#     Grouped by the status *type*, never the status name: the statuses in use
#     are the legacy CRM's (New Leads, Cold Lead, ...), not pipeline.py's, and a
#     type-based rule survives either set being renamed.
#   * LAST CONTACTED — the latest real touch on the lead: a human comment, an
#     email, a call, a note, a status change after the first, or the legacy
#     CRM's own last-status-change date. Assignments (ToDo) are not contact.
#     `tsi_contacted_today` is deliberately ignored: it is set on 680 of 717
#     leads by the legacy import and nothing ever resets it.
#   * NEGLECTED — available, and neither contacted nor added within the last
#     `Tender CRM Settings.lead_neglect_days` days (default 30).
#   * FOLLOW-UP — CRM Lead.tsi_next_follow_up, set by the salesperson (see
#     LEAD_FOLLOW_UP_FIELDS in setup.py).
#
# Permission follows api/README.md: the lead set comes from frappe.get_list, so
# crm's org_hierarchy condition and User Permissions decide what a user sees.
# The activity queries read raw tables but are reduced to that permitted set
# before anything is counted — they carry no permission of their own.

import frappe
from frappe.utils import add_days, cint, get_datetime, getdate, nowdate

DEFAULT_NEGLECT_DAYS = 30
DEFAULT_PERIOD_DAYS = 30

# Rows returned per list. The page is a working list, not an export; the full
# set is one click away on the Leads list.
LIST_LIMIT = 20

AVAILABLE_TYPES = ("Open", "Ongoing")
MANAGER_ROLES = {"System Manager", "Sales Manager"}

LEAD_FIELDS = [
	"name",
	"lead_name",
	"organization",
	"lead_owner",
	"status",
	"source",
	"territory",
	"tsi_sales_unit",
	"converted",
	"tsi_added_date",
	"tsi_converted_date",
	"tsi_last_status_change",
	"tsi_next_follow_up",
	"tsi_follow_up_note",
	"creation",
]


@frappe.whitelist()
def get_lead_dashboard(
	lead_owner: str | None = None,
	territory: str | None = None,
	sales_unit: str | None = None,
	from_date: str | None = None,
	to_date: str | None = None,
) -> dict:
	"""Return everything the Leads dashboard shows, in one round trip.

	The filters narrow what get_list already permits — they never widen it —
	so they are accepted from anyone; the page only *shows* them to managers.

	Snapshot figures (available, follow-ups, neglected) are as of today. Only
	the "flow" figures (new, contacted, converted, lost) use the period, which
	defaults to the last 30 days.
	"""
	today = getdate(nowdate())
	period_to = getdate(to_date) if to_date else today
	period_from = getdate(from_date) if from_date else add_days(period_to, -DEFAULT_PERIOD_DAYS)
	neglect_days = _neglect_days()
	neglect_cutoff = add_days(today, -neglect_days)

	statuses = {
		s.name: s
		for s in frappe.get_all(
			"CRM Lead Status", fields=["name", "type", "color", "position"], order_by="position asc"
		)
	}

	filters = {}
	if lead_owner:
		filters["lead_owner"] = lead_owner
	if territory:
		filters["territory"] = territory
	if sales_unit:
		filters["tsi_sales_unit"] = sales_unit

	leads = frappe.get_list("CRM Lead", filters=filters, fields=LEAD_FIELDS, limit_page_length=0)
	last_contacted = _last_contacted({lead.name for lead in leads})

	for lead in leads:
		status = statuses.get(lead.status)
		lead.status_type = status.type if status else "Open"
		lead.available = not lead.converted and lead.status_type in AVAILABLE_TYPES
		lead.added = getdate(lead.tsi_added_date or lead.creation)
		lead.follow_up = getdate(lead.tsi_next_follow_up) if lead.tsi_next_follow_up else None

		contacted = last_contacted.get(lead.name)
		if lead.tsi_last_status_change:
			legacy = getdate(lead.tsi_last_status_change)
			contacted = max(contacted, legacy) if contacted else legacy
		lead.last_contacted = contacted
		lead.neglected = lead.available and max(contacted or lead.added, lead.added) < neglect_cutoff

	available = [lead for lead in leads if lead.available]
	in_period = lambda d: d is not None and period_from <= getdate(d) <= period_to  # noqa: E731

	buckets = _follow_up_buckets(available, today)

	return {
		"as_of": today,
		"period": {"from": period_from, "to": period_to},
		"neglect_days": neglect_days,
		"kpis": {
			"available": len(available),
			"new": sum(1 for lead in leads if in_period(lead.added)),
			"overdue": buckets["overdue"]["count"],
			"due_today": buckets["today"]["count"],
			"contacted_today": sum(1 for lead in leads if lead.last_contacted == today),
			"contacted_in_period": sum(1 for lead in leads if in_period(lead.last_contacted)),
			"neglected": sum(1 for lead in available if lead.neglected),
			"converted": sum(1 for lead in leads if lead.converted and in_period(lead.tsi_converted_date)),
			"lost": sum(
				1
				for lead in leads
				if lead.status_type == "Lost" and in_period(lead.tsi_last_status_change)
			),
		},
		"follow_ups": buckets,
		"by_status": _by_status(available, statuses),
		"neglected": [
			_row(lead)
			for lead in sorted(
				(lead for lead in available if lead.neglected),
				key=lambda lead: lead.last_contacted or lead.added,
			)[:LIST_LIMIT]
		],
		"unworked": [
			_row(lead)
			for lead in sorted(
				(lead for lead in available if lead.status_type == "Open" and not lead.last_contacted),
				key=lambda lead: lead.added,
				reverse=True,
			)[:LIST_LIMIT]
		],
		"by_owner": _by_owner(leads, today, in_period) if _is_manager() else None,
		"by_source": _count_by(available, "source"),
		"by_territory": _count_by(available, "territory"),
	}


def _neglect_days():
	"""Tender CRM Settings.lead_neglect_days, or the default when unset or zero.

	The settings single on an existing site was saved before this field
	existed, so it reads back 0 rather than the JSON default until someone
	saves the form — zero is treated as "not configured", not "neglected
	immediately".
	"""
	if not frappe.get_meta("Tender CRM Settings").has_field("lead_neglect_days"):
		return DEFAULT_NEGLECT_DAYS
	return cint(frappe.db.get_single_value("Tender CRM Settings", "lead_neglect_days")) or DEFAULT_NEGLECT_DAYS


def _last_contacted(permitted):
	"""Map lead name -> date of its latest real touch, for leads in `permitted`.

	One grouped query per source over *all* CRM Lead rows, reduced to the
	permitted set in Python, rather than an `IN (...)` of every permitted name:
	the result is the same and the query stays cheap however many leads a user
	can see.

	The status log skips idx 1. crm writes the first row of every lead's log on
	insert (see api/feed.py _status_log_events), so it is the lead's creation —
	here, the legacy import for all 717 leads — not anyone contacting it.
	"""
	sources = [
		"""select reference_name, max(creation) from `tabComment`
		where reference_doctype = 'CRM Lead' and comment_type = 'Comment'
		group by reference_name""",
		"""select reference_name, max(communication_date) from `tabCommunication`
		where reference_doctype = 'CRM Lead' group by reference_name""",
		"""select reference_docname, max(creation) from `tabCRM Call Log`
		where reference_doctype = 'CRM Lead' group by reference_docname""",
		"""select reference_docname, max(creation) from `tabFCRM Note`
		where reference_doctype = 'CRM Lead' group by reference_docname""",
		"""select parent, max(from_date) from `tabCRM Status Change Log`
		where parenttype = 'CRM Lead' and idx > 1 group by parent""",
	]

	latest = {}
	for query in sources:
		for name, when in frappe.db.sql(query):
			if name not in permitted or not when:
				continue
			day = getdate(get_datetime(when))
			if name not in latest or day > latest[name]:
				latest[name] = day
	return latest


def _follow_up_buckets(available, today):
	"""Split available leads by their next follow-up date.

	Overdue is ordered oldest first (the longest-waiting at the top); the
	upcoming buckets soonest first. "Not set" is ordered by staleness, so the
	leads most in need of a date surface first.
	"""
	week_end = add_days(today, 7)
	groups = {"overdue": [], "today": [], "week": [], "later": [], "not_set": []}

	for lead in available:
		if not lead.follow_up:
			groups["not_set"].append(lead)
		elif lead.follow_up < today:
			groups["overdue"].append(lead)
		elif lead.follow_up == today:
			groups["today"].append(lead)
		elif lead.follow_up <= week_end:
			groups["week"].append(lead)
		else:
			groups["later"].append(lead)

	for key in ("overdue", "today", "week", "later"):
		groups[key].sort(key=lambda lead: lead.follow_up)
	groups["not_set"].sort(key=lambda lead: lead.last_contacted or lead.added)

	return {
		key: {"count": len(rows), "rows": [_row(lead) for lead in rows[:LIST_LIMIT]]}
		for key, rows in groups.items()
	}


def _by_status(available, statuses):
	"""Available leads per status, in the pipeline's own column order."""
	counts = {}
	for lead in available:
		counts[lead.status] = counts.get(lead.status, 0) + 1

	def position(name):
		status = statuses.get(name)
		return (status.position if status and status.position is not None else 999, name or "")

	return [
		{
			"status": name,
			"count": count,
			"color": statuses[name].color if name in statuses else None,
			"type": statuses[name].type if name in statuses else None,
		}
		for name, count in sorted(counts.items(), key=lambda item: position(item[0]))
	]


def _by_owner(leads, today, in_period):
	"""Per-salesperson workload, for managers. Unowned leads get their own row.

	An empty owner is a gap to close, not noise to hide — 44 leads have none on
	this site today — so it is returned as its own row with `owner: None`.
	"""
	rows = {}
	for lead in leads:
		row = rows.setdefault(
			lead.lead_owner,
			{
				"owner": lead.lead_owner,
				"available": 0,
				"overdue": 0,
				"due_today": 0,
				"contacted_today": 0,
				"neglected": 0,
				"converted": 0,
			},
		)
		if lead.last_contacted == today:
			row["contacted_today"] += 1
		if lead.converted and in_period(lead.tsi_converted_date):
			row["converted"] += 1
		if not lead.available:
			continue
		row["available"] += 1
		row["neglected"] += int(lead.neglected)
		if lead.follow_up:
			row["overdue"] += int(lead.follow_up < today)
			row["due_today"] += int(lead.follow_up == today)

	return sorted(rows.values(), key=lambda row: (row["owner"] is None, -row["available"]))


def _count_by(leads, field, limit=10):
	"""Top `limit` values of `field` across `leads`; unset values count as None."""
	counts = {}
	for lead in leads:
		counts[lead.get(field)] = counts.get(lead.get(field), 0) + 1
	return [
		{"value": value, "count": count}
		for value, count in sorted(counts.items(), key=lambda item: -item[1])[:limit]
	]


def _row(lead):
	"""The shape every lead list on the page renders, with a named route."""
	return {
		"name": lead.name,
		"lead_name": lead.lead_name or lead.name,
		"organization": lead.organization,
		"lead_owner": lead.lead_owner,
		"status": lead.status,
		"follow_up": lead.follow_up,
		"follow_up_note": lead.tsi_follow_up_note,
		"last_contacted": lead.last_contacted,
		"added": lead.added,
		"route": {"name": "Lead", "params": {"leadId": lead.name}},
	}


def _is_manager():
	return frappe.session.user == "Administrator" or bool(MANAGER_ROLES & set(frappe.get_roles()))
