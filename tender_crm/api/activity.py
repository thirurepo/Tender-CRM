# "When was this record last actually touched?" — one definition shared by the
# Leads dashboard (lead_dashboard.py) and the Follow-ups dashboard
# (follow_up_dashboard.py), so the two pages cannot disagree about whether a lead
# was contacted.
#
# A touch is a human comment, an email, a call or a note on the record, plus —
# for leads only, since only CRM Lead writes a status log — a status change
# after the first. Assignments (ToDo) are not contact: being given a lead is not
# the same as talking to it.
#
# Not a whitelisted endpoint. These queries read raw tables with no permission
# of their own; callers pass the set of record names the user may see (from
# frappe.get_list) and only those come back.

import frappe
from frappe.utils import get_datetime, getdate


def last_contacted(doctype, permitted=None):
	"""Map record name -> date of its latest touch, for `doctype` records.

	`permitted` is the set of names the caller is allowed to report on; None
	means no restriction, for callers that apply the permission boundary
	themselves further along. One grouped query per source over every row of
	the doctype, reduced in Python, rather than an `IN (...)` of every
	permitted name: same result, and the query stays cheap however many
	records a user can see.

	The status log skips idx 1. crm writes the first row of every lead's log on
	insert (see api/feed.py _status_log_events), so it is the lead's creation
	— here, the legacy import for all 717 leads — not anyone contacting it.
	"""
	sources = [
		(
			"""select reference_name, max(creation) from `tabComment`
			where reference_doctype = %s and comment_type = 'Comment'
			group by reference_name"""
		),
		(
			"""select reference_name, max(communication_date) from `tabCommunication`
			where reference_doctype = %s group by reference_name"""
		),
		(
			"""select reference_docname, max(creation) from `tabCRM Call Log`
			where reference_doctype = %s group by reference_docname"""
		),
		(
			"""select reference_docname, max(creation) from `tabFCRM Note`
			where reference_doctype = %s group by reference_docname"""
		),
	]
	if doctype == "CRM Lead":
		sources.append(
			"""select parent, max(from_date) from `tabCRM Status Change Log`
			where parenttype = %s and idx > 1 group by parent"""
		)

	latest = {}
	for query in sources:
		for name, when in frappe.db.sql(query, doctype):
			if not when or (permitted is not None and name not in permitted):
				continue
			day = getdate(get_datetime(when))
			if name not in latest or day > latest[name]:
				latest[name] = day
	return latest
