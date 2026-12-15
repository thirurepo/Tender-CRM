# Roster for Settings > Users in the Tender CRM SPA, plus territory assignment.
#
# crm.api.session.get_users decides who is a "CRM user" by crm's own Sales
# Manager / Sales User roles and has no notion of territories or of TSI CRM
# Global Access, so the screen it feeds cannot show what TSI needs. It stays
# vendor-owned and untouched; this is a separate endpoint the Users page reads
# instead. Roles are still granted in Frappe's own User form. Territories are
# assigned here: a user's territories are their User Permission rows on CRM
# Territory (many users may share a territory), which is what the territory access
# control in crm_overrides/territory_access.py enforces.

import frappe
from frappe import _

from tender_crm.crm_overrides.territory_access import clear_cache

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
	Territories are the user's User Permission rows on CRM Territory; a user with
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
		"User Permission",
		filters={"allow": "CRM Territory", "user": ["in", list(names)]},
		fields=["for_value", "user"],
		order_by="for_value asc",
	):
		territories_by_user.setdefault(row.user, []).append(row.for_value)

	for user in users:
		held = roles_by_user.get(user.name, set())
		user["roles"] = [r for r in ROSTER_ROLES if r in held]
		user["all_territories"] = "TSI CRM Global Access" in held
		user["territories"] = territories_by_user.get(user.name, [])

	return users


@frappe.whitelist()
def get_assignable_territories():
	"""Every CRM Territory with the users it is already assigned to.

	`users` is informational: a territory may be assigned to any number of people,
	so the picker shows who else has it rather than warning that it will be taken.
	"""
	if not VIEWER_ROLES & set(frappe.get_roles()):
		frappe.throw(_("Not permitted"), frappe.PermissionError)
	holders = {}
	for row in frappe.get_all(
		"User Permission", filters={"allow": "CRM Territory"}, fields=["for_value", "user"]
	):
		holders.setdefault(row.for_value, []).append(row.user)
	territories = frappe.get_all(
		"CRM Territory", fields=["name", "is_group"], order_by="name asc"
	)
	for territory in territories:
		territory["users"] = sorted(holders.get(territory.name, []))
	return territories


@frappe.whitelist()
def set_user_territories(user, territories=None):
	"""Make `user` assigned to exactly the given territories.

	Adds a User Permission for each newly listed territory and removes the ones the
	user no longer has; other users' assignments are never touched. Any number,
	including none, is allowed — a CRM user with none sees no CRM records once
	territory enforcement is on. Restricted to CRM Manager / System Manager because
	it changes who sees which clients, leads and deals.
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

	current = {
		row.for_value: row.name
		for row in frappe.get_all(
			"User Permission",
			filters={"user": user, "allow": "CRM Territory"},
			fields=["name", "for_value"],
		)
	}
	for territory in sorted(wanted - set(current)):
		frappe.get_doc(
			{
				"doctype": "User Permission",
				"user": user,
				"allow": "CRM Territory",
				"for_value": territory,
				# Scoped to CRM Territory itself, deliberately NOT all doctypes: if
				# Frappe applied the row to every Link field it would start
				# restricting users on its own, ahead of (and regardless of) the
				# Enforce Territory Access switch. The territory rule is applied by
				# crm_overrides/territory_access.py, behind that switch.
				"apply_to_all_doctypes": 0,
				"applicable_for": "CRM Territory",
			}
		).insert(ignore_permissions=True)
	for territory in sorted(set(current) - wanted):
		frappe.delete_doc("User Permission", current[territory], ignore_permissions=True)

	clear_cache()
	frappe.clear_cache(user=user)
	return sorted(wanted)
