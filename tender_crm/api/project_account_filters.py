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
