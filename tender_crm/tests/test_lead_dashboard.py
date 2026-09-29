# Tests for api/lead_dashboard.py. The bucketing and aggregation helpers are
# exercised on stub leads, so the cases hold whether or not the Next Follow-up
# fields have been migrated onto the site the tests run on. Every case rolls
# back: this bench's site is production (see CLAUDE.md, "Testing changes safely").

import frappe
from frappe.tests import IntegrationTestCase
from frappe.utils import add_days, getdate

from tender_crm.api.lead_dashboard import _by_owner, _count_by, _follow_up_buckets

TODAY = getdate("2026-09-29")


def _lead(name, follow_up=None, last_contacted=None, owner="a@example.com", **extra):
	return frappe._dict(
		name=name,
		lead_name=name,
		organization=None,
		lead_owner=owner,
		status="New Leads",
		tsi_follow_up_note=None,
		follow_up=follow_up,
		last_contacted=last_contacted,
		added=getdate("2026-01-01"),
		available=True,
		neglected=False,
		converted=0,
		tsi_converted_date=None,
		**extra,
	)


class TestLeadDashboard(IntegrationTestCase):
	def tearDown(self):
		frappe.db.rollback()

	def test_follow_up_buckets_split_on_today_and_one_week(self):
		leads = [
			_lead("overdue", add_days(TODAY, -3)),
			_lead("today", TODAY),
			_lead("week", add_days(TODAY, 7)),
			_lead("later", add_days(TODAY, 8)),
			_lead("unset"),
		]
		buckets = _follow_up_buckets(leads, TODAY)
		self.assertEqual(
			{key: [r["name"] for r in b["rows"]] for key, b in buckets.items()},
			{
				"overdue": ["overdue"],
				"today": ["today"],
				"week": ["week"],
				"later": ["later"],
				"not_set": ["unset"],
			},
		)

	def test_overdue_oldest_first_and_unset_stalest_first(self):
		leads = [
			_lead("o-recent", add_days(TODAY, -1)),
			_lead("o-old", add_days(TODAY, -10)),
			_lead("u-recent", last_contacted=add_days(TODAY, -1)),
			_lead("u-never"),
		]
		buckets = _follow_up_buckets(leads, TODAY)
		self.assertEqual([r["name"] for r in buckets["overdue"]["rows"]], ["o-old", "o-recent"])
		# Never contacted falls back to the added date, which is older.
		self.assertEqual([r["name"] for r in buckets["not_set"]["rows"]], ["u-never", "u-recent"])

	def test_rows_carry_a_named_route(self):
		row = _follow_up_buckets([_lead("CRM-LEAD-1", TODAY)], TODAY)["today"]["rows"][0]
		self.assertEqual(row["route"], {"name": "Lead", "params": {"leadId": "CRM-LEAD-1"}})

	def test_by_owner_keeps_unowned_row_last(self):
		leads = [
			_lead("x", owner=None),
			_lead("y", add_days(TODAY, -1), owner="b@example.com"),
			_lead("z", TODAY, last_contacted=TODAY, owner="b@example.com"),
		]
		rows = _by_owner(leads, TODAY, lambda d: False)
		self.assertEqual([r["owner"] for r in rows], ["b@example.com", None])
		self.assertEqual(
			{k: rows[0][k] for k in ("available", "overdue", "due_today", "contacted_today")},
			{"available": 2, "overdue": 1, "due_today": 1, "contacted_today": 1},
		)

	def test_count_by_orders_by_count(self):
		leads = [_lead(str(i), source=s) for i, s in enumerate(["Expo", None, "Expo"])]
		self.assertEqual(
			_count_by(leads, "source"),
			[{"value": "Expo", "count": 2}, {"value": None, "count": 1}],
		)
