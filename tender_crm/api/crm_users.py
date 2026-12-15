# Read-only roster for Settings > Users in the Tender CRM SPA.
#
# crm.api.session.get_users decides who is a "CRM user" by crm's own Sales
# Manager / Sales User roles and has no notion of territories or of TSI CRM
# Global Access, so the screen it feeds cannot show what TSI needs. It stays
# vendor-owned and untouched; this is a separate endpoint the Users page reads
# instead. Nothing here writes: access is granted in Frappe's own User form
# (roles) and on CRM Territory (territory manager), and this page only reflects
# it.

import frappe
from frappe import _

# Roles that put someone on the roster, highest first. Order is also the order
# they are shown in.
ROSTER_ROLES = ("System Manager", "CRM Manager", "CRM User", "TSI CRM Global Access")

# Who may see the roster. Anyone with CRM access can already see their
# colleagues' names across the app; the extra data here is roles and territories.
VIEWER_ROLES = {"System Manager", "Sales Manager", "CRM Manager", "CRM User", "Sales User"}


@frappe.whitelist()
def get_crm_users():
	"""Enabled users holding a CRM role, with those roles and their territories.

	A user qualifies through CRM User, CRM Manager or TSI CRM Global Access.
	System Manager is shown as a role when present but does not on its own put
	someone on the list — every administrator would otherwise appear.
	Territories are those the user is `territory_manager` of; a user with
	TSI CRM Global Access sees every territory, which `all_territories` flags so
	the page can say so rather than listing nothing.
	"""
	if not VIEWER_ROLES & set(frappe.get_roles()):
		frappe.throw(_("Not permitted"), frappe.PermissionError)

	qualifying = ("CRM Manager", "CRM User", "TSI CRM Global Access")
	names = set(
		frappe.get_all(
			"Has Role", filters={"role": ["in", qualifying], "parenttype": "User"}, pluck="parent"
		)
	)
	if not names:
		return []

	users = frappe.get_all(
		"User",
		filters={"name": ["in", list(names)], "enabled": 1},
		fields=["name", "full_name", "user_image"],
		order_by="full_name asc",
	)

	role_rows = frappe.get_all(
		"Has Role",
		filters={"parenttype": "User", "parent": ["in", list(names)], "role": ["in", ROSTER_ROLES]},
		fields=["parent", "role"],
	)
	roles_by_user = {}
	for row in role_rows:
		roles_by_user.setdefault(row.parent, set()).add(row.role)

	territories_by_user = {}
	for row in frappe.get_all(
		"CRM Territory",
		filters={"territory_manager": ["in", list(names)]},
		fields=["name", "territory_manager"],
		order_by="name asc",
	):
		territories_by_user.setdefault(row.territory_manager, []).append(row.name)

	for user in users:
		held = roles_by_user.get(user.name, set())
		user["roles"] = [r for r in ROSTER_ROLES if r in held]
		user["all_territories"] = "TSI CRM Global Access" in held
		user["territories"] = territories_by_user.get(user.name, [])

	return users
