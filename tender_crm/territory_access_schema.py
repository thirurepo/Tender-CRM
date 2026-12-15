# Schema for territory-based access control (see crm_overrides/territory_access.py).
#
# The rule: every record that belongs to a client or a lead carries its own
# territory, and access is decided from that one field. Lead, Organization and
# Deal already have a standard `territory`; everything else gets a `tsi_territory`
# Custom Field defined here, stamped from the parent by crm_overrides/territory_stamp.py.
#
# Why a stored field on each record rather than looking the parent up at read time:
# list queries, counts, group-bys and the activity feed all become a single indexed
# `territory IN (...)` predicate instead of a join through a polymorphic
# reference_doctype/reference_docname pair, and the rule reads the same on every
# doctype.
#
# Also created by tender_crm.setup.ensure_territory_access_fields for an already
# migrated site; the fixtures carry the same fields to a new one.

# Doctypes that hang off a client/lead/deal through reference_doctype +
# reference_docname (or reference_type + reference_name for ToDo / Comment).
# Maps doctype -> (type field, name field).
REFERENCE_FIELDS = {
    "CRM Task": ("reference_doctype", "reference_docname"),
    "FCRM Note": ("reference_doctype", "reference_docname"),
    "CRM Call Log": ("reference_doctype", "reference_docname"),
    "ToDo": ("reference_type", "reference_name"),
    "Comment": ("reference_doctype", "reference_name"),
}

# Doctypes that point at a CRM Organization through a plain Link field.
# Maps doctype -> the Link fieldname.
ORGANIZATION_LINKS = {
    "Contact": "tsi_organization",
    "Ticket": "organization",
    "Project Account": "organization",
}

# The CRM doctypes whose standard `territory` is the root of the rule.
ROOT_DOCTYPES = ("CRM Lead", "CRM Organization", "CRM Deal")


def _territory_field(dt, hidden):
    return {
        "dt": dt,
        "fieldname": "tsi_territory",
        "label": "Territory",
        "fieldtype": "Link",
        "options": "CRM Territory",
        "read_only": 1,
        "no_copy": 1,
        "search_index": 1,
        "hidden": 1 if hidden else 0,
        "description": "Copied from the client, lead or deal this record belongs to. Decides who may see it.",
    }


TERRITORY_ACCESS_FIELDS = [
    *[_territory_field(dt, hidden=True) for dt in REFERENCE_FIELDS],
    *[_territory_field(dt, hidden=False) for dt in ORGANIZATION_LINKS],
    {
        # A contact that belongs to a TSI employee (matched by email or user, or
        # a tendersoftware mailbox) is visible to every CRM user: it is our own
        # staff, not client data. Stamped by territory_stamp.stamp_contact.
        "dt": "Contact",
        "fieldname": "tsi_is_employee",
        "label": "TSI Employee",
        "fieldtype": "Check",
        "read_only": 1,
        "no_copy": 1,
        "search_index": 1,
        "default": "0",
        "description": "Set automatically for TSI staff contacts. These are visible to every CRM user.",
    },
]
