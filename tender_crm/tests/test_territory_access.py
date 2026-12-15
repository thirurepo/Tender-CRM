# Tests for territory access control (crm_overrides/territory_access.py and
# territory_stamp.py).
#
# These never write: they stub the enforcement switch, role and assignment lookups,
# and read only the real CRM Territory tree. That also means they run on a site
# that has not yet been migrated to have the tsi_territory columns.

import unittest
from unittest import mock

import frappe

from tender_crm.crm_overrides import territory_access as ta
from tender_crm.crm_overrides import territory_stamp as ts

ACCESS = "tender_crm.crm_overrides.territory_access"
STAMP = "tender_crm.crm_overrides.territory_stamp"


def _as(user, roles, assigned=(), enforced=True):
	"""Context stack making `user` hold `roles` and `assigned` territories."""
	return [
		mock.patch(f"{ACCESS}.is_enforced", return_value=enforced),
		mock.patch("frappe.get_roles", return_value=list(roles)),
		mock.patch(f"{ACCESS}.assigned_territories", return_value=list(assigned)),
	]


class _Stack:
	def __init__(self, patches):
		self.patches = patches

	def __enter__(self):
		ta.clear_cache()
		for p in self.patches:
			p.start()

	def __exit__(self, *exc):
		for p in self.patches:
			p.stop()
		ta.clear_cache()


def as_user(*args, **kwargs):
	return _Stack(_as(*args, **kwargs))


class TestWhoIsRestricted(unittest.TestCase):
	def test_unrestricted_users_get_none(self):
		for roles in (["System Manager"], ["Sales User", "TSI CRM Global Access"]):
			with as_user("u@x.com", roles):
				self.assertIsNone(ta.allowed_territories("u@x.com"), roles)

	def test_administrator_is_never_restricted(self):
		with as_user("Administrator", ["Sales User"]):
			self.assertIsNone(ta.allowed_territories("Administrator"))

	def test_switch_off_means_unrestricted(self):
		with as_user("u@x.com", ["Sales User"], ["Australia"], enforced=False):
			self.assertIsNone(ta.allowed_territories("u@x.com"))

	def test_non_crm_user_is_untouched(self):
		with as_user("hr@x.com", ["HR User", "Accounts User"]):
			self.assertIsNone(ta.allowed_territories("hr@x.com"))

	def test_crm_user_with_nothing_assigned_sees_nothing(self):
		with as_user("u@x.com", ["CRM User"]):
			self.assertEqual(ta.allowed_territories("u@x.com"), [])
			self.assertEqual(ta.lead_conditions("u@x.com"), "1=0")

	def test_assignment_includes_descendants(self):
		# Uses the real tree: All Territories is the parent of every territory.
		everything = set(frappe.get_all("CRM Territory", pluck="name"))
		with as_user("m@x.com", ["Sales Manager"], ["All Territories"]):
			self.assertEqual(set(ta.allowed_territories("m@x.com")), everything)

	def test_leaf_assignment_is_only_itself(self):
		with as_user("u@x.com", ["Sales User"], ["Australia"]):
			self.assertEqual(ta.allowed_territories("u@x.com"), ["Australia"])


class TestConditions(unittest.TestCase):
	def test_unrestricted_adds_no_condition(self):
		with as_user("u@x.com", ["System Manager"]):
			for fn in (
				ta.lead_conditions,
				ta.organization_conditions,
				ta.deal_conditions,
				ta.contact_conditions,
				ta.comment_conditions,
				ta.todo_conditions,
			):
				self.assertEqual(fn("u@x.com"), "")

	def test_lead_condition_names_the_territory_column(self):
		with as_user("u@x.com", ["Sales User"], ["Australia"]):
			self.assertEqual(
				ta.lead_conditions("u@x.com"), "`tabCRM Lead`.`territory` in ('Australia')"
			)
			self.assertEqual(
				ta.ticket_conditions("u@x.com"), "`tabTicket`.`tsi_territory` in ('Australia')"
			)

	def test_values_are_escaped(self):
		with as_user("u@x.com", ["Sales User"]):
			with mock.patch(f"{ACCESS}.allowed_territories", return_value=["a'b"]):
				self.assertIn("'a\\'b'", ta.lead_conditions("u@x.com"))

	def test_comments_are_only_held_back_when_about_a_crm_record(self):
		with as_user("u@x.com", ["Sales User"], ["Australia"]):
			sql = ta.comment_conditions("u@x.com")
		self.assertIn("`tabComment`.`reference_doctype` not in ('CRM Lead', 'CRM Organization', 'CRM Deal')", sql)
		self.assertIn("`tabComment`.`tsi_territory` in ('Australia')", sql)

	def test_contact_condition_keeps_staff_and_erp_contacts(self):
		with as_user("u@x.com", ["Sales User"], ["Australia"]):
			sql = ta.contact_conditions("u@x.com")
		self.assertIn("`tabContact`.`tsi_territory` in ('Australia')", sql)
		self.assertIn("`tabContact`.`tsi_is_employee` = 1", sql)
		self.assertIn("'Customer', 'Supplier'", sql)

	def test_conditions_are_valid_sql(self):
		"""Run each against the real tables it does not need new columns for."""
		with as_user("u@x.com", ["Sales User"], ["Australia"]):
			for doctype, fn in (
				("CRM Lead", ta.lead_conditions),
				("CRM Organization", ta.organization_conditions),
				("CRM Deal", ta.deal_conditions),
				("CRM Territory", ta.territory_conditions),
			):
				frappe.db.sql(f"select name from `tab{doctype}` where {fn('u@x.com')} limit 1")


class TestHasPermission(unittest.TestCase):
	def _doc(self, doctype, **fields):
		doc = frappe._dict(doctype=doctype, name=fields.pop("name", "X-1"), **fields)
		doc.is_new = lambda: False
		return doc

	def test_explicit_true_when_unrestricted(self):
		# Frappe reads None from this hook as "denied", so this must be True.
		with as_user("u@x.com", ["System Manager"]):
			self.assertIs(ta.has_permission(self._doc("CRM Lead", territory="Anywhere"), "read", "u@x.com"), True)

	def test_in_and_out_of_scope(self):
		with as_user("u@x.com", ["Sales User"], ["Australia"]):
			inside = self._doc("CRM Lead", territory="Australia")
			outside = self._doc("CRM Lead", territory="United Kingdom")
			self.assertIs(ta.has_permission(inside, "write", "u@x.com"), True)
			self.assertIs(ta.has_permission(outside, "read", "u@x.com"), False)
			self.assertIs(ta.has_permission(outside, "write", "u@x.com"), False)

	def test_creating_is_judged_by_validate_not_here(self):
		with as_user("u@x.com", ["Sales User"], ["Australia"]):
			new = frappe._dict(doctype="CRM Lead", name=None)
			new.is_new = lambda: True
			self.assertIs(ta.has_permission(new, "create", "u@x.com"), True)

	def test_comment_on_other_doctypes_is_never_blocked(self):
		with as_user("u@x.com", ["Sales User"], ["Australia"]):
			hr = self._doc("Comment", reference_doctype="Employee", tsi_territory=None)
			crm = self._doc("Comment", reference_doctype="CRM Lead", tsi_territory="United Kingdom")
			self.assertIs(ta.has_permission(hr, "read", "u@x.com"), True)
			self.assertIs(ta.has_permission(crm, "read", "u@x.com"), False)

	def test_contact_rules(self):
		link = frappe._dict(link_doctype="Customer")
		with as_user("u@x.com", ["Sales User"], ["Australia"]):
			cases = [
				(dict(tsi_territory="Australia"), True),
				(dict(tsi_territory="United Kingdom", tsi_organization="ORG"), False),
				(dict(tsi_is_employee=1), True),
				(dict(tsi_organization=None, links=[link]), True),
				(dict(tsi_organization=None, links=[]), False),
				(dict(tsi_organization="ORG", tsi_territory="United Kingdom", links=[link]), False),
			]
			for fields, expected in cases:
				doc = self._doc("Contact", **fields)
				self.assertIs(ta.has_permission(doc, "read", "u@x.com"), expected, fields)

	def test_every_hooked_doctype_is_handled(self):
		hooks = frappe.get_hooks("permission_query_conditions", app_name="tender_crm")
		for doctype, methods in hooks.items():
			for method in methods:
				self.assertTrue(callable(frappe.get_attr(method)), f"{doctype}: {method}")
		with as_user("u@x.com", ["Sales User"], ["Australia"]):
			for doctype in hooks:
				doc = self._doc(doctype, territory="Australia", tsi_territory="Australia", name="Australia")
				# Must return a bool for every guarded doctype, never raise or return None.
				self.assertIn(ta.has_permission(doc, "read", "u@x.com"), (True, False), doctype)


class TestCrmOwnerRulePatch(unittest.TestCase):
	def test_crm_functions_this_patch_wraps_still_exist(self):
		"""Tripwire for a crm upgrade renaming what install_crm_patch wraps."""
		from crm.permissions import org_hierarchy

		for name in ("_permission_query_conditions", "_has_permission"):
			self.assertTrue(callable(getattr(org_hierarchy, name, None)), name)

	def test_owner_rule_steps_aside_only_while_enforced(self):
		from crm.permissions import org_hierarchy

		ta.install_crm_patch()
		self.assertTrue(org_hierarchy._tsi_territory_patched)
		with mock.patch(f"{ACCESS}.is_enforced", return_value=True):
			self.assertEqual(org_hierarchy._permission_query_conditions("u@x.com", "CRM Lead"), "")
			self.assertIs(org_hierarchy._has_permission(mock.Mock(), "read", "u@x.com", "CRM Lead"), True)
		with mock.patch(f"{ACCESS}.is_enforced", return_value=False):
			# Off: crm's own answer for a plain Sales User is its owner filter.
			with mock.patch("frappe.get_roles", return_value=["Sales User"]):
				self.assertTrue(org_hierarchy._permission_query_conditions("u@x.com", "CRM Lead"))

	def test_patch_is_idempotent(self):
		from crm.permissions import org_hierarchy

		ta.install_crm_patch()
		first = org_hierarchy._permission_query_conditions
		ta.install_crm_patch()
		self.assertIs(org_hierarchy._permission_query_conditions, first)


class TestStamping(unittest.TestCase):
	def test_staff_mailbox_domain(self):
		def contact(*emails, user=None):
			return frappe._dict(email_ids=[frappe._dict(email_id=e) for e in emails], user=user)

		with mock.patch("frappe.db.exists", return_value=False):
			for email in ("a@tendersoftware.in", "B@TenderSoftware.com"):
				self.assertTrue(ts.is_tsi_employee(contact(email)), email)
			for email in ("brent@tender.net.au", "x@gmail.com", "y@nottendersoftware.com"):
				self.assertFalse(ts.is_tsi_employee(contact(email)), email)

	def test_staff_by_employee_email_or_user(self):
		stub = frappe._dict(email_ids=[frappe._dict(email_id="dev@gmail.com")], user=None)
		with mock.patch("frappe.db.exists") as exists:
			exists.side_effect = lambda doctype, *a, **k: (
				True if doctype == "DocType" or (a and a[0] == {"personal_email": ["in", ["dev@gmail.com"]]}) else False
			)
			self.assertTrue(ts.is_tsi_employee(stub))
		with_user = frappe._dict(email_ids=[], user="dev@corp.com")
		with mock.patch("frappe.db.exists", return_value=True):
			self.assertTrue(ts.is_tsi_employee(with_user))

	def test_territory_is_mandatory_for_leads_and_clients(self):
		doc = frappe._dict(doctype="CRM Lead", territory=None)
		with as_user("u@x.com", ["Sales User"], ["Australia", "United Kingdom"]), mock.patch(
			f"{STAMP}.is_enforced", return_value=True
		), mock.patch(f"{STAMP}.assigned_territories", return_value=["Australia", "United Kingdom"]):
			with self.assertRaises(frappe.MandatoryError):
				ts.require_territory(doc)

	def test_single_assignment_is_filled_in(self):
		doc = frappe._dict(doctype="CRM Lead", territory=None)
		with as_user("u@x.com", ["Sales User"], ["Australia"]), mock.patch(
			f"{STAMP}.is_enforced", return_value=True
		), mock.patch(f"{STAMP}.assigned_territories", return_value=["Australia"]):
			ts.require_territory(doc)
		self.assertEqual(doc.territory, "Australia")

	def test_cannot_use_a_territory_outside_your_own(self):
		doc = frappe._dict(doctype="CRM Organization", territory="United Kingdom")
		with as_user("u@x.com", ["Sales User"], ["Australia"]), mock.patch(
			f"{STAMP}.is_enforced", return_value=True
		), mock.patch("frappe.session", frappe._dict(user="u@x.com")):
			with self.assertRaises(frappe.PermissionError):
				ts.require_territory(doc)

	def test_switch_off_enforces_nothing(self):
		doc = frappe._dict(doctype="CRM Lead", territory=None)
		with mock.patch(f"{STAMP}.is_enforced", return_value=False):
			ts.require_territory(doc)  # does not raise
		self.assertIsNone(doc.territory)

	def test_deal_follows_client_then_lead(self):
		territories = {("CRM Organization", "ORG"): "Australia", ("CRM Lead", "LEAD"): "International"}
		with mock.patch(f"{STAMP}.territory_of", side_effect=lambda dt, n: territories.get((dt, n))), mock.patch(
			f"{STAMP}.is_enforced", return_value=False
		):
			with_client = frappe._dict(organization="ORG", lead="LEAD", territory="International")
			ts.stamp_deal(with_client)
			self.assertEqual(with_client.territory, "Australia")
			lead_only = frappe._dict(organization=None, lead="LEAD", territory=None)
			ts.stamp_deal(lead_only)
			self.assertEqual(lead_only.territory, "International")

	def test_hooks_are_wired(self):
		events = frappe.get_hooks("doc_events", app_name="tender_crm")
		for doctype in ("CRM Lead", "CRM Organization", "CRM Deal", "Contact", "Ticket",
				"Project Account", "CRM Task", "FCRM Note", "CRM Call Log", "ToDo", "Comment"):
			self.assertIn(doctype, events)
		for doctype, handlers in events.items():
			for names in handlers.values():
				for name in names:
					self.assertTrue(callable(frappe.get_attr(name)), f"{doctype}: {name}")
