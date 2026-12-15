# Roster for Settings > Users in the Tender CRM SPA, plus territory assignment.
#
# crm.api.session.get_users decides who is a "CRM user" by crm's own Sales
# Manager / Sales User roles and has no notion of territories or of TSI CRM
# Global Access, so the screen it feeds cannot show what TSI needs. It stays
# vendor-owned and untouched; this is a separate endpoint the Users page reads
# instead. Roles are still granted in Frappe's own User form. Territories are
# assigned here: a user's territories are the CRM Territory rows whose
# `territory_manager` is that user, so assigning means writing that field.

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


@frappe.whitelist()
def get_assignable_territories():
	"""Every CRM Territory with its current manager, for the territory picker.

	The manager is returned so the UI can warn that picking a territory already
	held by someone else moves it: `territory_manager` holds one user, so a
	territory cannot belong to two people at once.
	"""
	if not VIEWER_ROLES & set(frappe.get_roles()):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	return frappe.get_all(
		"CRM Territory",
		fields=["name", "territory_manager", "is_group"],
		order_by="name asc",
	)


@frappe.whitelist()
def set_user_territories(user, territories=None):
	"""Make `user` the manager of exactly the given territories.

	Territories newly listed are assigned to the user (taking them over from any
	previous manager); territories the user managed that are no longer listed
	are cleared. Any number, including none, is allowed. Restricted to CRM
	Manager / System Manager because it changes who sees which deals.
	"""
	if not {"System Manager", "CRM Manager"} & set(frappe.get_roles()):
		frappe.throw(_("Only a CRM Manager can change territories"), frappe.PermissionError)

	territories = frappe.parse_json(territories) or []
	if not frappe.db.exists("User", {"name": user, "enabled": 1}):
		frappe.throw(_("User {0} not found or disabled").format(user))

	wanted = set(territories)
	missing = [t for t in wanted if not frappe.db.exists("CRM Territory", t)]
	if missing:
		frappe.throw(_("Unknown territory: {0}").format(", ".join(missing)))

	current = set(frappe.get_all("CRM Territory", filters={"territory_manager": user}, pluck="name"))
	# set_value, not save(): only one column changes and CRM Territory is a
	# nested set whose save would needlessly rebuild lft/rgt.
	for name in wanted - current:
		frappe.db.set_value("CRM Territory", name, "territory_manager", user)
	for name in current - wanted:
		frappe.db.set_value("CRM Territory", name, "territory_manager", None)

	frappe.clear_cache()
	return sorted(wanted)
