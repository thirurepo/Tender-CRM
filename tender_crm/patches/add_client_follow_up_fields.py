# Follow-ups dashboard schema (see tender_crm/api/follow_up_dashboard.py):
# CRM Lead's Follow-up Owner, CRM Organization's Next Follow-up / Note / Owner,
# both onto their existing side panels, and the one-shot "Track follow-ups" tick
# on the working and at-risk client statuses. Tender Client Status.track_follow_ups
# itself is a doctype field, synced by migrate before this patch runs.
#
# The Custom Fields also ship as fixtures (tender_crm/fixtures/custom_field.json),
# which is what a fresh install uses; this is what puts them on a migrated site.

from tender_crm.setup import (
    ensure_client_follow_up_fields,
    ensure_follow_up_side_panels,
    ensure_lead_follow_up_fields,
    seed_client_status_tracking,
)


def execute():
    ensure_lead_follow_up_fields()
    ensure_client_follow_up_fields()
    ensure_follow_up_side_panels()
    seed_client_status_tracking()
