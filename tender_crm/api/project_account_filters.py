# Link-dropdown search for the Project Accounts filters.
#
# The Organization and Account filters used to offer every CRM Organization /
# ERPNext Customer on the site. Here they offer only the values that appear on
# Project Accounts the logged-in user can actually open, so the dropdown never
# lists a client whose accounts the user cannot see (territory access applies
# through get_list's permission conditions).

import frappe
from frappe.utils import cint

# Project Account fieldname -> the link doctype the dropdown would normally search.
_FIELD_BY_DOCTYPE = {"CRM Organization": "organization", "Customer": "account"}


@frappe.whitelist()
def search_link(doctype: str, txt: str = "", page_length: int = 20):
	"""Distinct `doctype` values on the user's visible Project Accounts matching `txt`.

	Returns `[{value, description}]`, the shape frappe.desk.search.search_link
	gives, so the frontend Link control needs no second code path.
	"""
	field = _FIELD_BY_DOCTYPE.get(doctype)
	if not field:
		frappe.throw(frappe._("Unsupported filter"), frappe.PermissionError)

	rows = frappe.get_list(
		"Project Account",
		filters={field: ["like", f"%{txt or ''}%"]},
		fields=[field],
		group_by=field,
		order_by=f"{field} asc",
		limit_page_length=min(cint(page_length) or 20, 100),
		distinct=False,
	)
	return [{"value": r[field], "description": ""} for r in rows if r.get(field)]


@frappe.whitelist()
def search_flexi_projects(txt: str = "", doctype: str = "", filters=None, page_length: int = 20):
	"""Distinct project names in Flexi Hours for one Account, matching `txt`.

	Backs the Project dropdown on a Project Account. Project Account.project is
	free text that must equal Flexi Hours.project for hours to be attributed, so
	offering the names already logged there removes spelling drift. `filters` is
	`{"account": <Customer>}`; with no account the list is empty, since the same
	project name can exist under several customers. `doctype` is the Link
	control's sentinel and is ignored.

	Only names leave this function, so reading Flexi Hours directly (sales roles
	have no read on it) is safe once the caller may read Project Account.
	"""
	frappe.has_permission("Project Account", "read", throw=True)
	if not frappe.db.table_exists("Flexi Hours"):
		return []

	filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or {})
	account = filters.get("account") if isinstance(filters, dict) else None
	if not account:
		return []

	rows = frappe.db.sql(
		"""
		SELECT DISTINCT project FROM `tabFlexi Hours`
		WHERE company = %(account)s AND project IS NOT NULL AND project != ''
			AND project LIKE %(txt)s
		ORDER BY project ASC LIMIT %(limit)s
		""",
		{"account": account, "txt": f"%{txt or ''}%", "limit": min(cint(page_length) or 20, 100)},
		as_dict=True,
	)
	return [{"value": r.project, "description": ""} for r in rows]
