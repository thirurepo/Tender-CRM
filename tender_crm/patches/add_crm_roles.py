# Creates the CRM Manager / CRM User roles. See crm_overrides/user_roles.py.

from tender_crm.crm_overrides.user_roles import ensure_crm_roles


def execute():
    ensure_crm_roles()
