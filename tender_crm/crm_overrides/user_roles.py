# CRM Manager / CRM User roles, kept in lockstep with crm's Sales Manager /
# Sales User roles.
#
# Why this exists: crm gates every endpoint and every doctype permission on the
# *Sales* roles (crm/api/__init__.py, crm/api/session.py, the DocPerm rows on
# CRM Lead/Deal/...), and its Settings > Users screen ("Add existing user",
# "Invite user", the role dropdown) assigns only those. We must not edit crm, so
# rather than re-pointing its permissions at new roles we mirror the two:
#
#     Sales Manager  <->  CRM Manager      (a manager is also a user, as in crm)
#     Sales User     <->  CRM User
#
# Rights stay exactly crm's; the CRM roles are the TSI-facing names that show up
# in Desk > User and can be reported on. A Frappe user becomes a CRM user only
# when someone grants one of these roles (or adds them in the CRM Users screen) —
# nothing is granted to existing users implicitly.
#
# Runs in User.validate, so the mirrored roles land in the same save as the
# change that caused them.

import frappe

# (CRM role, crm's equivalent). Order is manager first.
ROLE_PAIRS = (
	("CRM Manager", "Sales Manager"),
	("CRM User", "Sales User"),
)
CRM_ROLES = tuple(pair[0] for pair in ROLE_PAIRS)


def ensure_crm_roles():
	"""Create the CRM Manager and CRM User roles if missing. Idempotent.

	`desk_access` is on because CRM users authenticate as desk users, same as
	the Support Agent role (see setup.ensure_support_agent_role).
	"""
	for role in CRM_ROLES:
		if frappe.db.exists("Role", role):
			continue
		frappe.get_doc({"doctype": "Role", "role_name": role, "desk_access": 1}).insert(
			ignore_permissions=True
		)


def sync_crm_roles(doc, method=None):
	"""User.validate: mirror role grants/revocations between the two role sets.

	Only the roles *changed in this save* are mirrored, compared with the saved
	copy. Comparing full state instead would make it impossible to revoke
	anything: the surviving partner role would just re-grant its twin.
	A manager always carries the user role too, matching crm's own behaviour.
	"""
	# Skip the roles being absent (CRM-only site before setup ran) rather than
	# blocking a user save on them.
	if not all(frappe.db.exists("Role", r) for r in CRM_ROLES):
		return

	before = doc.get_doc_before_save()
	old = {d.role for d in before.roles} if before else set()
	new = {d.role for d in doc.roles}
	added, removed = new - old, old - new

	for crm_role, sales_role in ROLE_PAIRS:
		for a, b in ((crm_role, sales_role), (sales_role, crm_role)):
			if a in added and b not in new:
				doc.append("roles", {"role": b})
				new.add(b)
			if a in removed and b in new:
				doc.set("roles", [d for d in doc.roles if d.role != b])
				new.discard(b)

	# Manager implies user, in both vocabularies.
	for manager, user in (("CRM Manager", "CRM User"), ("Sales Manager", "Sales User")):
		if manager in new and user not in new:
			doc.append("roles", {"role": user})
			new.add(user)


def sync_existing_users(dry_run: bool = True):
	"""Give CRM roles to users who already hold Sales roles. Preview by default.

	One-off backfill, deliberately not a patch: it edits real users' roles, so
	run it with dry_run=True, read the list, then call again with dry_run=False.
	"""
	ensure_crm_roles()
	pending = []
	for crm_role, sales_role in ROLE_PAIRS:
		holders = set(frappe.get_all("Has Role", {"role": sales_role, "parenttype": "User"}, pluck="parent"))
		have = set(frappe.get_all("Has Role", {"role": crm_role, "parenttype": "User"}, pluck="parent"))
		pending += [(u, crm_role) for u in sorted(holders - have - {"Administrator", "Guest"})]

	if dry_run:
		return pending

	for user, role in pending:
		doc = frappe.get_doc("User", user)
		doc.flags.ignore_permissions = True
		doc.append("roles", {"role": role})
		doc.save()
	frappe.db.commit()
	return pending
