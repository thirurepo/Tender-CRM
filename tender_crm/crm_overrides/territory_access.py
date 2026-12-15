# Territory-based access control: who may see and edit which CRM records.
#
# THE RULE
# A user sees a client, lead or deal only if its territory is one of the
# territories assigned to them, or a descendant of one (assigning "All Territories"
# therefore means everything). Every record that belongs to a client or lead —
# contacts, tickets, project accounts, notes, tasks, call logs, to-dos, comments —
# carries its own territory (see territory_access_schema.py / territory_stamp.py)
# and is held to the same test. Nothing outside the user's territories is listed,
# opened, counted, searched, or edited.
#
# WHO IS RESTRICTED
# Only CRM users: someone holding CRM User / CRM Manager / Sales User / Sales
# Manager and neither System Manager nor TSI CRM Global Access. Everyone else —
# including HR, accounts and support staff who share this site — is untouched, so
# switching this on cannot change what they see in ERPNext or HRMS. A restricted
# user with no territory assigned sees nothing (the safe default).
#
# WHERE ASSIGNMENTS LIVE
# Frappe User Permissions on CRM Territory, one row per user per territory, scoped
# to the CRM Territory doctype only (applicable_for) so Frappe's own enforcement
# never runs ahead of the switch below. That gives many users per territory and
# shows up in Desk > User Permission. Written from Settings > Users in the SPA
# (api/crm_users.py), never by hand.
#
# THE SWITCH
# Tender CRM Settings > Enforce Territory Access. Off by default so deploying this
# code (and the fields it needs) changes nothing until the territory backfill has
# stamped existing records. While it is off every function here behaves as
# "unrestricted" and the crm owner rule is left exactly as upstream wrote it.
#
# crm's OWN OWNER RULE
# crm limits a Sales User to leads and deals they own or are assigned, through
# crm.permissions.org_hierarchy. Frappe ANDs every app's permission hook, and a
# hook can only narrow, so territory visibility could never widen past it. When
# enforcement is on, install_crm_patch() makes those two functions step aside
# (territory becomes the rule). It is a runtime wrap, not an edit to crm, and is
# a no-op when the switch is off. tests/test_territory_access.py fails loudly if
# a future crm upgrade renames the functions it wraps.

import frappe

SETTINGS = "Tender CRM Settings"

# Roles that make someone a CRM user subject to territory restriction.
CRM_ROLES = frozenset({"CRM User", "CRM Manager", "Sales User", "Sales Manager"})

# Roles that see every territory.
UNRESTRICTED_ROLES = frozenset({"System Manager", "TSI CRM Global Access"})

# The doctypes whose standard `territory` field is the root of the rule.
ROOT_DOCTYPES = ("CRM Lead", "CRM Organization", "CRM Deal")

# Mail domains that mark a contact as TSI's own staff.
STAFF_DOMAIN_PREFIX = "tendersoftware."

# ERP link types: a contact attached to one of these belongs to accounting, not
# the CRM, and must stay visible to the ERP users who pick it on an invoice.
ERP_LINK_TYPES = ("Customer", "Supplier")


# ---------------------------------------------------------------------------
# Who is restricted, and to what
# ---------------------------------------------------------------------------


def is_enforced() -> bool:
	"""True when Tender CRM Settings > Enforce Territory Access is on."""
	return bool(frappe.db.get_single_value(SETTINGS, "enforce_territory_access"))


def is_restricted(user: str | None = None) -> bool:
	"""True if territory rules apply to `user` right now."""
	user = user or frappe.session.user
	if user == "Administrator" or not is_enforced():
		return False
	roles = set(frappe.get_roles(user))
	if roles & UNRESTRICTED_ROLES:
		return False
	return bool(roles & CRM_ROLES)


def _request_cache() -> dict:
	"""Per-request memo, so one page load does not re-read assignments per query."""
	cache = getattr(frappe.local, "tsi_territory_cache", None)
	if cache is None:
		cache = frappe.local.tsi_territory_cache = {}
	return cache


def clear_cache():
	frappe.local.tsi_territory_cache = {}


def assigned_territories(user: str) -> list[str]:
	"""Territories assigned to `user` directly (not their descendants)."""
	return frappe.get_all(
		"User Permission",
		filters={"user": user, "allow": "CRM Territory"},
		pluck="for_value",
		order_by="for_value asc",
	)


def expand_with_descendants(names) -> list[str]:
	"""`names` plus every territory beneath them in the CRM Territory tree.

	Walks `parent_crm_territory` rather than the nested-set lft/rgt columns. On
	this site those are 0 for every row (the territories were seeded without a
	tree rebuild), so a lft/rgt range join would match every territory and quietly
	give each user access to all of them. The parent link is the source of truth
	and the tree is a handful of rows.
	"""
	wanted = {n for n in names if n}
	if not wanted:
		return []
	children = {}
	for name, parent in frappe.db.sql("select name, parent_crm_territory from `tabCRM Territory`"):
		children.setdefault(parent, []).append(name)
	found, queue = set(wanted), list(wanted)
	while queue:
		for child in children.get(queue.pop(), []):
			if child not in found:
				found.add(child)
				queue.append(child)
	return sorted(found)


def allowed_territories(user: str | None = None) -> list[str] | None:
	"""Every territory `user` may see, or None when they are unrestricted.

	An empty list is meaningful: a restricted user with nothing assigned sees
	nothing. Callers must test `is None`, never truthiness.
	"""
	user = user or frappe.session.user
	cache = _request_cache()
	if user not in cache:
		cache[user] = (
			expand_with_descendants(assigned_territories(user)) if is_restricted(user) else None
		)
	return cache[user]


# ---------------------------------------------------------------------------
# SQL conditions (list views, counts, group-by, link pickers)
# ---------------------------------------------------------------------------


def _in_clause(doctype: str, field: str, names) -> str:
	if not names:
		return "1=0"
	values = ", ".join(frappe.db.escape(n) for n in names)
	return f"`tab{doctype}`.`{field}` in ({values})"


def _simple_conditions(doctype: str, field: str):
	"""Build a permission_query_conditions hook that filters `field` on `doctype`."""

	def conditions(user=None, doctype=None, _doctype=doctype, _field=field):
		allowed = allowed_territories(user)
		return "" if allowed is None else _in_clause(_doctype, _field, allowed)

	conditions.__name__ = f"{doctype.lower().replace(' ', '_')}_conditions"
	return conditions


lead_conditions = _simple_conditions("CRM Lead", "territory")
organization_conditions = _simple_conditions("CRM Organization", "territory")
deal_conditions = _simple_conditions("CRM Deal", "territory")
task_conditions = _simple_conditions("CRM Task", "tsi_territory")
note_conditions = _simple_conditions("FCRM Note", "tsi_territory")
call_log_conditions = _simple_conditions("CRM Call Log", "tsi_territory")
ticket_conditions = _simple_conditions("Ticket", "tsi_territory")
project_account_conditions = _simple_conditions("Project Account", "tsi_territory")
# A territory picker should offer a user only their own territories.
territory_conditions = _simple_conditions("CRM Territory", "name")


def _referenced_conditions(doctype: str, type_field: str, user):
	"""Rows of a polymorphic doctype (Comment, ToDo): only CRM references are held back.

	Comments and ToDos are everyone's — HR, accounts, support — so the test applies
	solely to rows that point at a client, lead or deal. All other rows pass
	untouched.
	"""
	allowed = allowed_territories(user)
	if allowed is None:
		return ""
	roots = ", ".join(frappe.db.escape(d) for d in ROOT_DOCTYPES)
	return (
		f"(`tab{doctype}`.`{type_field}` not in ({roots}) "
		f"or {_in_clause(doctype, 'tsi_territory', allowed)})"
	)


def comment_conditions(user=None, doctype=None):
	return _referenced_conditions("Comment", "reference_doctype", user)


def todo_conditions(user=None, doctype=None):
	return _referenced_conditions("ToDo", "reference_type", user)


def contact_conditions(user=None, doctype=None):
	"""A contact is visible if it is in scope, is TSI staff, or belongs to the ERP.

	1. Its client is in the user's territories (tsi_territory is the client's).
	2. It is one of our own staff (tsi_is_employee) — visible to every CRM user.
	3. It has no client but is attached to an ERPNext Customer/Supplier: that is
	   accounting's contact, not CRM data, and must stay pickable on an invoice.
	Anything else with no client is hidden until someone links it to one.
	"""
	allowed = allowed_territories(user)
	if allowed is None:
		return ""
	erp_types = ", ".join(frappe.db.escape(t) for t in ERP_LINK_TYPES)
	return (
		"("
		f"{_in_clause('Contact', 'tsi_territory', allowed)}"
		" or `tabContact`.`tsi_is_employee` = 1"
		" or (ifnull(`tabContact`.`tsi_organization`, '') = ''"
		" and `tabContact`.`name` in (select dl.parent from `tabDynamic Link` dl"
		f" where dl.parenttype = 'Contact' and dl.link_doctype in ({erp_types})))"
		")"
	)


# ---------------------------------------------------------------------------
# Single-document checks (opening a record, editing, deleting)
# ---------------------------------------------------------------------------

_TERRITORY_FIELD = {
	"CRM Lead": "territory",
	"CRM Organization": "territory",
	"CRM Deal": "territory",
	"CRM Task": "tsi_territory",
	"FCRM Note": "tsi_territory",
	"CRM Call Log": "tsi_territory",
	"Ticket": "tsi_territory",
	"Project Account": "tsi_territory",
}

# doctype -> field naming the doctype a row references.
_REFERENCE_TYPE_FIELD = {"Comment": "reference_doctype", "ToDo": "reference_type"}


def _in_scope(doc, allowed: list[str]) -> bool:
	doctype = doc.doctype
	if doctype in _REFERENCE_TYPE_FIELD:
		if doc.get(_REFERENCE_TYPE_FIELD[doctype]) not in ROOT_DOCTYPES:
			return True
		return doc.get("tsi_territory") in allowed
	if doctype == "Contact":
		if doc.get("tsi_is_employee") or doc.get("tsi_territory") in allowed:
			return True
		if doc.get("tsi_organization"):
			return False
		return any(
			link.link_doctype in ERP_LINK_TYPES for link in (doc.get("links") or [])
		)
	if doctype == "CRM Territory":
		return doc.name in allowed
	return doc.get(_TERRITORY_FIELD[doctype]) in allowed


def has_permission(doc, ptype=None, user=None, debug=False):
	"""Controller permission hook, shared by every doctype this module guards.

	Frappe treats anything falsy from a has_permission hook — including None —
	as a denial, so this must return an explicit True when it has no objection.
	A record not yet saved cannot be judged here; territory_stamp's validate
	hooks check the territory a user is trying to put on it.
	"""
	allowed = allowed_territories(user)
	if allowed is None or ptype == "create" or not getattr(doc, "name", None) or doc.is_new():
		return True
	return _in_scope(doc, allowed)


# ---------------------------------------------------------------------------
# Making crm's owner rule step aside
# ---------------------------------------------------------------------------


def install_crm_patch():
	"""Wrap crm's owner-based Lead/Deal permission functions. Idempotent.

	See the module header. When enforcement is off the originals run untouched.
	"""
	try:
		from crm.permissions import org_hierarchy
	except ImportError:  # crm absent (build step, CRM-less site): nothing to wrap
		return
	if getattr(org_hierarchy, "_tsi_territory_patched", False):
		return

	original_conditions = org_hierarchy._permission_query_conditions
	original_has_permission = org_hierarchy._has_permission

	def conditions(user, doctype):
		if is_enforced():
			return ""
		return original_conditions(user, doctype)

	def has_perm(doc, ptype, user, doctype):
		if is_enforced():
			return True
		return original_has_permission(doc, ptype, user, doctype)

	org_hierarchy._permission_query_conditions = conditions
	org_hierarchy._has_permission = has_perm
	org_hierarchy._tsi_territory_patched = True
