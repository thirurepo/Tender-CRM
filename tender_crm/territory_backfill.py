# One-off backfill that brings existing data in line with territory access control.
#
# Deliberately NOT a patch. These steps bulk-UPDATE real records (about 66,000
# comments, every contact, every deal) and create the User Permission rows that
# decide who sees what the moment enforcement is switched on. Per this repo's
# rules that needs a preview and an explicit go-ahead, so a migrate must never
# do it silently. Run from the bench root:
#
#   bench --site erp.tendersoftware.in execute tender_crm.territory_backfill.preview
#   bench --site erp.tendersoftware.in execute tender_crm.territory_backfill.run --kwargs "{'confirm': True}"
#
# `preview` changes nothing and reports, per step, how many rows would change.
# `run` refuses to do anything unless confirm=True. Every step is idempotent and
# only touches rows that differ from what they should be, so re-running is safe
# and a second `preview` should report zeros.
#
# Order of go-live: migrate -> preview -> run(confirm=True) -> preview (all zeros)
# -> tick Tender CRM Settings > Enforce Territory Access.

import frappe

from tender_crm.crm_overrides.territory_stamp import is_tsi_employee
from tender_crm.territory_access_schema import ORGANIZATION_LINKS, REFERENCE_FIELDS

# Each step: (label, count SQL, update SQL). Both share one FROM/WHERE so the
# preview counts exactly the rows the update will touch.
_DEAL_STEPS = [
	(
		"Deals take their client's territory",
		"""select count(*) from `tabCRM Deal` d
		join `tabCRM Organization` o on o.name = d.organization
		where ifnull(d.territory, '') != ifnull(o.territory, '') and ifnull(o.territory, '') != ''""",
		"""update `tabCRM Deal` d
		join `tabCRM Organization` o on o.name = d.organization
		set d.territory = o.territory
		where ifnull(d.territory, '') != ifnull(o.territory, '') and ifnull(o.territory, '') != ''""",
	),
	(
		"Client-less deals take their lead's territory",
		"""select count(*) from `tabCRM Deal` d
		join `tabCRM Lead` l on l.name = d.lead
		where ifnull(d.organization, '') = '' and ifnull(d.territory, '') != ifnull(l.territory, '')
			and ifnull(l.territory, '') != ''""",
		"""update `tabCRM Deal` d
		join `tabCRM Lead` l on l.name = d.lead
		set d.territory = l.territory
		where ifnull(d.organization, '') = '' and ifnull(d.territory, '') != ifnull(l.territory, '')
			and ifnull(l.territory, '') != ''""",
	),
]


def _link_steps():
	"""Contacts, tickets and project accounts take their client's territory."""
	steps = []
	for doctype, field in ORGANIZATION_LINKS.items():
		if not (frappe.db.exists("DocType", doctype) and frappe.db.has_column(doctype, "tsi_territory")):
			continue
		condition = f"""ifnull(t.tsi_territory, '') != ifnull(o.territory, '')"""
		steps.append(
			(
				f"{doctype} takes its client's territory",
				f"select count(*) from `tab{doctype}` t join `tabCRM Organization` o on o.name = t.`{field}` where {condition}",
				f"update `tab{doctype}` t join `tabCRM Organization` o on o.name = t.`{field}` "
				f"set t.tsi_territory = o.territory where {condition}",
			)
		)
	return steps


def _reference_steps():
	"""Notes, tasks, calls, to-dos and comments take the territory of what they reference."""
	steps = []
	for doctype, (type_field, name_field) in REFERENCE_FIELDS.items():
		if not frappe.db.has_column(doctype, "tsi_territory"):
			continue
		for root in ("CRM Lead", "CRM Organization", "CRM Deal"):
			condition = (
				f"t.`{type_field}` = '{root}' and ifnull(t.tsi_territory, '') != ifnull(r.territory, '') "
				"and ifnull(r.territory, '') != ''"
			)
			join = f"join `tab{root}` r on r.name = t.`{name_field}`"
			steps.append(
				(
					f"{doctype} on a {root.replace('CRM ', '').lower()} takes its territory",
					f"select count(*) from `tab{doctype}` t {join} where {condition}",
					f"update `tab{doctype}` t {join} set t.tsi_territory = r.territory where {condition}",
				)
			)
	return steps


def _all_steps():
	return _DEAL_STEPS + _link_steps() + _reference_steps()


def _staff_contacts_to_change():
	"""Contacts whose TSI-employee flag is wrong, as [(name, new_value)]."""
	if not frappe.db.has_column("Contact", "tsi_is_employee"):
		return []
	emails = {}
	for parent, email in frappe.db.sql("select parent, email_id from `tabContact Email`"):
		emails.setdefault(parent, []).append(frappe._dict(email_id=email))
	changes = []
	for name, user, current in frappe.db.sql(
		"select name, `user`, ifnull(tsi_is_employee, 0) from tabContact"
	):
		stub = frappe._dict(email_ids=emails.get(name, []), user=user)
		wanted = 1 if is_tsi_employee(stub) else 0
		if wanted != current:
			changes.append((name, wanted))
	return changes


def _assignments_to_create():
	"""territory_manager assignments that have no User Permission yet, as [(user, territory)]."""
	existing = set(
		frappe.db.sql("select user, for_value from `tabUser Permission` where allow = 'CRM Territory'")
	)
	rows = frappe.db.sql(
		"""select t.territory_manager, t.name from `tabCRM Territory` t
		join tabUser u on u.name = t.territory_manager and u.enabled = 1
		where ifnull(t.territory_manager, '') != ''"""
	)
	return [(user, territory) for user, territory in rows if (user, territory) not in existing]


def preview():
	"""Report, without changing anything, what `run` would do."""
	report = {}
	for label, count_sql, _update in _all_steps():
		report[label] = frappe.db.sql(count_sql)[0][0]
	report["Contacts whose TSI-employee flag changes"] = len(_staff_contacts_to_change())
	assignments = _assignments_to_create()
	report["User Permission rows created from territory managers"] = len(assignments)

	print("\nTerritory access backfill — PREVIEW (nothing was changed)")
	print("-" * 64)
	for label, count in report.items():
		print(f"{count:>8}  {label}")
	if assignments:
		print("\nTerritory assignments that would be created:")
		for user, territory in assignments:
			print(f"          {user}  ->  {territory}")
	print()
	return report


def run(confirm=False):
	"""Apply the backfill. Refuses unless confirm=True; see the module header."""
	if not confirm:
		frappe.throw(
			"This updates real records. Run `preview` first, then pass confirm=True once it has been approved."
		)
	done = {}
	for label, _count, update_sql in _all_steps():
		frappe.db.sql(update_sql)
		done[label] = frappe.db.sql("select row_count()")[0][0]
		frappe.db.commit()

	for name, wanted in _staff_contacts_to_change():
		frappe.db.set_value("Contact", name, "tsi_is_employee", wanted, update_modified=False)
	frappe.db.commit()

	for user, territory in _assignments_to_create():
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": user,
				"allow": "CRM Territory",
				"for_value": territory,
				# Same scoping as api/crm_users.set_user_territories: territory
				# doctype only, so Frappe does not enforce ahead of the switch.
				"apply_to_all_doctypes": 0,
				"applicable_for": "CRM Territory",
			}
		).insert(ignore_permissions=True)
	frappe.db.commit()
	frappe.clear_cache()
	print("Backfill complete. Run preview again; every line should now be 0.")
	return done
