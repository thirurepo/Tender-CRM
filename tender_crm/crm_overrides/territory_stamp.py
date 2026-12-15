# Keeps every record's territory in step with the client / lead it belongs to.
#
# territory_access.py decides who may see a record from that record's own
# territory field. This module is what makes the field true:
#
#   * a client or lead cannot exist without a territory, and a restricted user
#     can only choose one of theirs;
#   * a deal takes its client's territory (else its lead's);
#   * a contact, ticket, project account, note, task, call log, to-do or comment
#     is stamped with the territory of what it hangs off, when it is saved;
#   * when a client's, lead's or deal's territory changes, everything beneath it
#     is re-stamped in the same save.
#
# None of this is conditional on the enforcement switch except the *mandatory*
# and *scope* checks: stamping runs always, so the data is already correct on the
# day an administrator turns enforcement on. Stamping never raises — a record that
# cannot be traced to a territory is simply left unstamped (and is hidden from
# restricted users until it is linked).

import frappe
from frappe import _

from tender_crm.crm_overrides.territory_access import (
	ROOT_DOCTYPES,
	STAFF_DOMAIN_PREFIX,
	allowed_territories,
	assigned_territories,
	is_enforced,
)
from tender_crm.territory_access_schema import ORGANIZATION_LINKS, REFERENCE_FIELDS


def territory_of(doctype: str, name: str | None) -> str | None:
	"""The territory of a client, lead or deal; None for anything else."""
	if not name or doctype not in ROOT_DOCTYPES:
		return None
	return frappe.db.get_value(doctype, name, "territory")


def _has_stamp_field(doc) -> bool:
	"""False on a half-migrated site where the Custom Field is not there yet."""
	return doc.meta.has_field("tsi_territory")


def _skip() -> bool:
	return bool(frappe.flags.in_patch or frappe.flags.in_install or frappe.flags.in_migrate)


# ---------------------------------------------------------------------------
# Clients and leads: territory is mandatory and must be one the user may use
# ---------------------------------------------------------------------------


def _check_in_scope(territory: str, user: str):
	allowed = allowed_territories(user)
	if allowed is not None and territory not in allowed:
		frappe.throw(
			_("You can only use the territories assigned to you. {0} is not one of them.").format(
				frappe.bold(territory)
			),
			frappe.PermissionError,
		)


def require_territory(doc, method=None):
	"""CRM Lead / CRM Organization validate: no territory, no record.

	A user with exactly one territory assigned gets it filled in rather than an
	error, because there is nothing to choose.
	"""
	if _skip() or not is_enforced():
		return
	user = frappe.session.user
	if not doc.get("territory"):
		assigned = assigned_territories(user)
		if len(assigned) == 1:
			doc.territory = assigned[0]
		else:
			frappe.throw(
				_("Territory is required: every {0} must belong to a territory.").format(
					_(doc.doctype)
				),
				frappe.MandatoryError,
			)
	_check_in_scope(doc.territory, user)


# ---------------------------------------------------------------------------
# Deals follow their client, else their lead
# ---------------------------------------------------------------------------


def stamp_deal(doc, method=None):
	"""CRM Deal validate: territory comes from the client, else the lead."""
	if _skip():
		return
	territory = territory_of("CRM Organization", doc.get("organization")) or territory_of(
		"CRM Lead", doc.get("lead")
	)
	if territory:
		doc.territory = territory
	if not is_enforced():
		return
	if not doc.get("territory"):
		frappe.throw(
			_("A deal needs a client or lead with a territory."), frappe.MandatoryError
		)
	_check_in_scope(doc.territory, frappe.session.user)


# ---------------------------------------------------------------------------
# Records that belong to a client / lead / deal
# ---------------------------------------------------------------------------


def stamp_via_organization(doc, method=None):
	"""Ticket / Project Account validate: territory of the client it points at."""
	if _has_stamp_field(doc):
		doc.tsi_territory = territory_of("CRM Organization", doc.get(ORGANIZATION_LINKS[doc.doctype]))


def stamp_from_reference(doc, method=None):
	"""Task / Note / Call Log / ToDo / Comment: territory of the record referenced.

	Comment sees every comment on the site, so the rows that are not about a
	client, lead or deal return on the first line.
	"""
	type_field, name_field = REFERENCE_FIELDS[doc.doctype]
	reference_doctype = doc.get(type_field)
	if reference_doctype not in ROOT_DOCTYPES or not _has_stamp_field(doc):
		return
	territory = territory_of(reference_doctype, doc.get(name_field))
	if territory:
		doc.tsi_territory = territory


def is_tsi_employee(doc) -> bool:
	"""True if a contact is one of TSI's own staff rather than a client's person.

	Any one of: a tendersoftware.* mailbox, an email that matches an Employee's
	company / personal / preferred email, or a linked user that is an Employee's.
	"""
	emails = {
		(row.email_id or "").strip().lower() for row in (doc.get("email_ids") or []) if row.email_id
	}
	if any(e.rsplit("@", 1)[-1].startswith(STAFF_DOMAIN_PREFIX) for e in emails if "@" in e):
		return True
	if not frappe.db.exists("DocType", "Employee"):
		return False
	if doc.get("user") and frappe.db.exists("Employee", {"user_id": doc.user}):
		return True
	if emails:
		listed = list(emails)
		for field in ("company_email", "personal_email", "prefered_email"):
			if frappe.db.exists("Employee", {field: ["in", listed]}):
				return True
	return False


def stamp_contact(doc, method=None):
	"""Contact validate: client's territory, and whether this is TSI staff."""
	if not _has_stamp_field(doc):
		return
	doc.tsi_territory = territory_of("CRM Organization", doc.get("tsi_organization"))
	if doc.meta.has_field("tsi_is_employee"):
		doc.tsi_is_employee = 1 if is_tsi_employee(doc) else 0


# ---------------------------------------------------------------------------
# A territory change flows down
# ---------------------------------------------------------------------------


def _restamp_references(doctype: str, name: str, territory: str | None):
	for child, (type_field, name_field) in REFERENCE_FIELDS.items():
		if frappe.db.has_column(child, "tsi_territory"):
			frappe.db.sql(
				f"update `tab{child}` set tsi_territory = %s "
				f"where `{type_field}` = %s and `{name_field}` = %s",
				(territory, doctype, name),
			)


def _restamp_deals(where_field: str, value: str, territory: str | None, only_unowned=False):
	extra = " and ifnull(organization, '') = ''" if only_unowned else ""
	deals = frappe.db.sql_list(
		f"select name from `tabCRM Deal` where `{where_field}` = %s{extra}", value
	)
	for deal in deals:
		frappe.db.set_value("CRM Deal", deal, "territory", territory, update_modified=False)
		_restamp_references("CRM Deal", deal, territory)


def cascade_territory(doc, method=None):
	"""CRM Lead / Organization / Deal on_update: re-stamp what hangs off a moved record."""
	before = doc.get_doc_before_save()
	if not before or before.get("territory") == doc.get("territory"):
		return
	territory = doc.get("territory")

	_restamp_references(doc.doctype, doc.name, territory)
	if doc.doctype == "CRM Organization":
		for child, field in ORGANIZATION_LINKS.items():
			if frappe.db.has_column(child, "tsi_territory"):
				frappe.db.sql(
					f"update `tab{child}` set tsi_territory = %s where `{field}` = %s",
					(territory, doc.name),
				)
		_restamp_deals("organization", doc.name, territory)
	elif doc.doctype == "CRM Lead":
		# A deal follows its client first; only client-less deals follow the lead.
		_restamp_deals("lead", doc.name, territory, only_unowned=True)
