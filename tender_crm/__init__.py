__version__ = "0.0.1"

# Territory access control needs crm's owner-based Lead/Deal permission functions to
# step aside while enforcement is on (see crm_overrides/territory_access.py). Frappe
# imports this package before it resolves any hook, in every process — web workers,
# background workers, bench console — so wrapping here covers them all.
# Never allowed to break an import: if crm is missing or has changed shape, the
# wrap is simply skipped and crm's own rule stays in force (fail closed).
try:
    from tender_crm.crm_overrides.territory_access import install_crm_patch

    install_crm_patch()
except Exception:  # noqa: BLE001 - see comment above
    pass
