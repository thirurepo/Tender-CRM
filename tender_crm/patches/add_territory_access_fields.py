# Thin wrapper over tender_crm.setup.ensure_territory_access_fields — see that function
# and territory_access_schema.py for the why. Also called from install.py, since a
# fresh install skips patches.

from tender_crm.setup import ensure_territory_access_fields


def execute():
    ensure_territory_access_fields()
