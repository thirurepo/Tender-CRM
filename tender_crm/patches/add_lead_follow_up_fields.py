# Creates CRM Lead's Next Follow-up fields and puts them on the existing Lead
# side panel (see LEAD_FOLLOW_UP_FIELDS in tender_crm/setup.py) — what the Leads
# dashboard (tender_crm/api/lead_dashboard.py) buckets follow-ups by.
#
# The fields also ship as fixtures (tender_crm/fixtures/custom_field.json), which
# is what a fresh install uses; this is what puts them on an already-migrated site.

from tender_crm.setup import ensure_lead_follow_up_fields, ensure_lead_follow_up_side_panel


def execute():
    ensure_lead_follow_up_fields()
    ensure_lead_follow_up_side_panel()
