# Keeps Project Account.timesheet_hours / last_timesheet_date in step with
# tsiconnect's Flexi Timesheet. timesheet_hours is the hours on the most recent
# day any were logged (today, for an account worked today), not an all-time total
# — that is what the list is ordered and read by.
#
# Why stored, not computed per request: the Project Accounts list is served by
# crm's generic get_data, which can only sort and show real columns. Storing the
# two figures makes the "Timesheet Hours" column and the "most recently worked
# first" order work with no custom list endpoint. The cost is staleness of up to
# an hour (see hooks.scheduler_events) — acceptable for a list ordering.
#
# Reads tsiconnect's tables by name and imports nothing from it (CLAUDE.md,
# "Related apps"). The matching rule and counted activities are the ones the
# Timesheet tab uses, imported from api/project_account_timesheet.py so the list
# and the tab can never disagree.

import frappe
from frappe.utils import flt

from tender_crm.api.project_account_timesheet import COUNTED_ACTIVITIES


def refresh_timesheet_hours():
	"""Recompute hours and last-logged date for every Project Account.

	Idempotent. Writes only rows whose figures changed, and with
	update_modified=False so a background refresh does not bump "Last Modified"
	or flood the timeline. No-ops where Flexi Timesheet is not installed.
	"""
	if not (
		frappe.db.table_exists("Flexi Timesheet") and frappe.db.table_exists("Flexi Hours")
	):
		return

	totals = {
		(r.company, r.project): r
		for r in frappe.db.sql(
			"""
			SELECT d.company, d.project, d.last_date, SUM(d.hours) AS hours
			FROM (
				SELECT fh.company, fh.project, ts.date, fh.hours,
					MAX(ts.date) OVER (PARTITION BY fh.company, fh.project) AS last_date
				FROM `tabFlexi Hours` fh
				INNER JOIN `tabFlexi Timesheet` ts
					ON ts.name = fh.parent AND fh.parenttype = 'Flexi Timesheet'
				WHERE fh.activity IN %(activities)s
			) d
			WHERE d.date = d.last_date
			GROUP BY d.company, d.project, d.last_date
			""",
			{"activities": COUNTED_ACTIVITIES},
			as_dict=True,
		)
	}

	for pa in frappe.get_all(
		"Project Account",
		fields=["name", "account", "project", "timesheet_hours", "last_timesheet_date"],
		ignore_permissions=True,
	):
		row = totals.get((pa.account, pa.project))
		hours = flt(row.hours, 2) if row else 0.0
		last_date = row.last_date if row else None
		if flt(pa.timesheet_hours, 2) == hours and pa.last_timesheet_date == last_date:
			continue
		frappe.db.set_value(
			"Project Account",
			pa.name,
			{"timesheet_hours": hours, "last_timesheet_date": last_date},
			update_modified=False,
		)
