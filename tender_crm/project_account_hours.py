# Keeps Project Account.timesheet_hours / last_timesheet_date in step with
# tsiconnect's Flexi Timesheet. timesheet_hours is the hours on the most recent
# day any were logged (today, for an account worked today), not an all-time total
# — that is what the list is ordered and read by.
#
# Why stored, not computed per request: the Project Accounts list is served by
# crm's generic get_data, which can only sort and show real columns. Storing the
# two figures makes the "Timesheet Hours" column and the "most recently worked
# first" order work with no custom list endpoint. The cost is staleness of up to
# an hour at worst (see hooks.scheduler_events), and in practice seconds: saving
# or deleting a Flexi Timesheet refreshes just the accounts it touched
# (refresh_for_timesheet, wired in hooks.doc_events). The hourly job is the safety
# net for anything that bypasses doc events (imports, bulk SQL, a handler that
# failed).
#
# Reads tsiconnect's tables by name and imports nothing from it (CLAUDE.md,
# "Related apps"). The matching rule and counted activities are the ones the
# Timesheet tab uses, imported from api/project_account_timesheet.py so the list
# and the tab can never disagree.

import frappe
from frappe.utils import flt

from tender_crm.api.project_account_timesheet import COUNTED_ACTIVITIES


def refresh_timesheet_hours(pairs=None):
	"""Recompute hours and last-logged date for Project Accounts.

	`pairs` is an optional iterable of (account, project) to limit the work to;
	omitted, every Project Account is refreshed. Idempotent. Writes only rows whose
	figures changed, and with update_modified=False so a refresh does not bump
	"Last Modified" or flood the timeline. No-ops where Flexi Timesheet is not
	installed.
	"""
	if not (
		frappe.db.table_exists("Flexi Timesheet") and frappe.db.table_exists("Flexi Hours")
	):
		return {"processed": 0, "skipped": "Flexi Timesheet not installed"}

	pairs = sorted({(a, p) for a, p in (pairs or []) if a and p}) if pairs is not None else None
	if pairs is not None and not pairs:
		return {"processed": 0, "updated": 0}

	params = {"activities": COUNTED_ACTIVITIES}
	pair_sql = ""
	if pairs is not None:
		clauses = []
		for i, (account, project) in enumerate(pairs):
			params[f"a{i}"], params[f"p{i}"] = account, project
			clauses.append(f"(fh.company = %(a{i})s AND fh.project = %(p{i})s)")
		pair_sql = " AND (" + " OR ".join(clauses) + ")"

	totals = {
		(r.company, r.project): r
		for r in frappe.db.sql(
			f"""
			SELECT d.company, d.project, d.last_date, SUM(d.hours) AS hours
			FROM (
				SELECT fh.company, fh.project, ts.date, fh.hours,
					MAX(ts.date) OVER (PARTITION BY fh.company, fh.project) AS last_date
				FROM `tabFlexi Hours` fh
				INNER JOIN `tabFlexi Timesheet` ts
					ON ts.name = fh.parent AND fh.parenttype = 'Flexi Timesheet'
				WHERE fh.activity IN %(activities)s{pair_sql}
			) d
			WHERE d.date = d.last_date
			GROUP BY d.company, d.project, d.last_date
			""",
			params,
			as_dict=True,
		)
	}

	filters = {"account": ["in", [a for a, _p in pairs]]} if pairs is not None else {}
	wanted = set(pairs) if pairs is not None else None
	checked = updated = 0
	for pa in frappe.get_all(
		"Project Account",
		filters=filters,
		fields=["name", "account", "project", "timesheet_hours", "last_timesheet_date"],
		ignore_permissions=True,
	):
		if wanted is not None and (pa.account, pa.project) not in wanted:
			continue
		checked += 1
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
		updated += 1

	# Returned for CRM Cron Log; the doc-event caller ignores it.
	return {"processed": checked, "updated": updated}


def refresh_for_timesheet(doc, method=None):
	"""Doc-event handler: refresh the accounts a Flexi Timesheet touches.

	Runs on save (on_update) and delete (after_delete). Covers both the rows as
	saved and the rows as they were before this save, so editing a row's Account or
	Project refreshes the old pair as well as the new one.

	Must never abort the timesheet being saved (CLAUDE.md, document-event
	handlers), so a failure is logged and swallowed; the hourly job repairs it.
	"""
	try:
		pairs = {(row.company, row.project) for row in doc.get("flexi_hours") or []}
		before = doc.get_doc_before_save() if method == "on_update" else None
		if before:
			pairs |= {(row.company, row.project) for row in before.get("flexi_hours") or []}
		refresh_timesheet_hours(pairs)
	except Exception:
		frappe.log_error(
			frappe.get_traceback(),
			f"Tender CRM: could not refresh Project Account hours for {getattr(doc, 'name', '?')}"[:140],
		)
