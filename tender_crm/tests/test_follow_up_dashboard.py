# Tests for api/follow_up_dashboard.py — who owns a follow-up, how items are
# bucketed, and the per-owner roll-up. Built on stub items so they hold whether
# or not the follow-up fields are migrated on the site the tests run on. Every
# case rolls back: this bench's site is production (CLAUDE.md, "Testing changes
# safely").

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate

from tender_crm.api.follow_up_dashboard import _buckets, _by_owner, _item

TODAY = getdate("2026-09-29")


def _stub(name, record_owner="a@example.com", follow_up_owner=None, follow_up=None, **extra):
	item = _item(
		type=extra.pop("type", "lead"),
		doctype="CRM Lead",
		name=name,
		title=name,
		subtitle=None,
		status="New Leads",
		record_owner=record_owner,
		follow_up_owner=follow_up_owner,
		follow_up=follow_up,
		note=None,
		added="2026-01-01",
		last_contacted=extra.pop("last_contacted", None),
		route={"name": "Lead", "params": {"leadId": name}},
	)
	item.days_overdue = extra.pop("days_overdue", 0)
	item.escalated = extra.pop("escalated", False)
	return item


class TestFollowUpDashboard(IntegrationTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_follow_up_owner_overrides_record_owner(self):
		item = _stub("x", record_owner="a@example.com", follow_up_owner="b@example.com")
		self.assertEqual(item.owner, "b@example.com")
		self.assertTrue(item.delegated)

	def test_empty_follow_up_owner_falls_back_to_record_owner(self):
		item = _stub("x", record_owner="a@example.com")
		self.assertEqual(item.owner, "a@example.com")
		self.assertFalse(item.delegated)

	def test_administrator_counts_as_no_owner(self):
		self.assertIsNone(_stub("x", record_owner="Administrator").owner)
		self.assertIsNone(_stub("y", record_owner=None).owner)

	def test_buckets_and_orders(self):
		items = [
			_stub("o-1", follow_up=add_days(TODAY, -1)),
			_stub("o-5", follow_up=add_days(TODAY, -5)),
			_stub("t", follow_up=TODAY),
			_stub("w", follow_up=add_days(TODAY, 7)),
			_stub("l", follow_up=add_days(TODAY, 8)),
			_stub("n", last_contacted=add_days(TODAY, -2)),
		]
		buckets = _buckets(items, TODAY)
		names = {key: [r["name"] for r in b["rows"]] for key, b in buckets.items()}
		self.assertEqual(
			names,
			{"overdue": ["o-5", "o-1"], "today": ["t"], "week": ["w"], "later": ["l"], "not_set": ["n"]},
		)

	def test_by_owner_counts_escalations_and_puts_unowned_last(self):
		items = [
			_stub("a1", follow_up=add_days(TODAY, -4), escalated=True),
			_stub("a2", follow_up=TODAY, type="client"),
			_stub("u", record_owner="Administrator"),
		]
		rows = _by_owner(items, TODAY)
		self.assertEqual([r["owner"] for r in rows], ["a@example.com", None])
		self.assertEqual(
			{k: rows[0][k] for k in ("tracked", "leads", "clients", "escalated", "overdue", "due_today")},
			{"tracked": 2, "leads": 1, "clients": 1, "escalated": 1, "overdue": 1, "due_today": 1},
		)
		self.assertEqual(rows[1]["not_set"], 1)
