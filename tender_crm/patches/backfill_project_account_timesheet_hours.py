# Fills the new Timesheet Hours / Last Timesheet Date fields on existing Project
# Accounts. Derived data, recomputed hourly anyway; this just avoids an empty
# column until the first scheduled run. See tender_crm/project_account_hours.py.

from tender_crm.project_account_hours import refresh_timesheet_hours


def execute():
    refresh_timesheet_hours()
