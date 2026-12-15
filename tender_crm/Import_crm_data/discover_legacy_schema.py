# Step 1 of the legacy CRM top-up migration: discover what the old database
# holds, and what Tender CRM already has, WITHOUT reading any customer data.
#
# Only metadata is collected — table names, row counts, column names/types,
# foreign keys, and the oldest/newest value of each date column — so the output
# file is safe to share back for building the table -> doctype mapping and the
# gap report (step 2). No row contents, names, emails or comment text are read.
#
# Deliberately NOT a patch and not wired into hooks.py: it is a one-off
# analysis tool, run by hand on the bench server (see legacy_db.py for the
# connection setup):
#
#   bench --site erp.tendersoftware.in execute \
#       tender_crm.Import_crm_data.discover_legacy_schema.run
#
# Output: <site>/private/files/legacy_discovery/legacy_schema_report.json
# (private files are not web-served). Nothing is written to the old database
# (the session is read-only) and nothing is written to Tender CRM's database.

import json
import os
from datetime import date, datetime

import frappe

from tender_crm.Import_crm_data.legacy_db import fetch_all, legacy_connection

DATE_TYPES = ("date", "datetime", "timestamp")

# Tender CRM doctypes the migration touches, with the legacy-key field each one
# carries (None where no such field exists yet). Used to show how much of the
# current data is already traceable back to the old CRM.
TENDER_SIDE = {
    "CRM Organization": "tsi_legacy_lead_name",
    "Contact": "tsi_legacy_primary_email",
    "CRM Lead": "tsi_legacy_id",
    "Comment": "tsi_legacy_comment_id",
}


def run():
    """Write the discovery report and print a short summary."""
    report = {
        "generated_at": datetime.now().isoformat(timespec="seconds"),
        "legacy": _inspect_legacy(),
        "tender_crm": _inspect_tender_crm(),
    }

    out_dir = frappe.get_site_path("private", "files", "legacy_discovery")
    os.makedirs(out_dir, exist_ok=True)
    out_path = os.path.join(out_dir, "legacy_schema_report.json")
    with open(out_path, "w") as handle:
        json.dump(report, handle, indent=2, default=_json_default)

    tables = report["legacy"]["tables"]
    print(f"Legacy tables: {len(tables)}")
    for name, info in sorted(tables.items(), key=lambda item: -item[1]["row_count"])[:25]:
        print(f"  {name:<40} {info['row_count']:>9} rows")
    print(f"\nReport written to: {out_path}")
    return out_path


def _inspect_legacy():
    """Collect metadata for every base table in the legacy database."""
    with legacy_connection() as conn:
        schema = fetch_all(conn, "SELECT DATABASE()")[0][0]
        table_names = [
            row[0]
            for row in fetch_all(
                conn,
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = %s AND table_type = 'BASE TABLE' "
                "ORDER BY table_name",
                (schema,),
            )
        ]

        columns = {}
        for table, column, col_type, nullable, key in fetch_all(
            conn,
            "SELECT table_name, column_name, column_type, is_nullable, column_key "
            "FROM information_schema.columns WHERE table_schema = %s "
            "ORDER BY table_name, ordinal_position",
            (schema,),
        ):
            columns.setdefault(table, []).append(
                {"name": column, "type": col_type, "nullable": nullable, "key": key}
            )

        foreign_keys = {}
        for table, column, ref_table, ref_column in fetch_all(
            conn,
            "SELECT table_name, column_name, referenced_table_name, referenced_column_name "
            "FROM information_schema.key_column_usage "
            "WHERE table_schema = %s AND referenced_table_name IS NOT NULL",
            (schema,),
        ):
            foreign_keys.setdefault(table, []).append(
                {"column": column, "references": f"{ref_table}.{ref_column}"}
            )

        tables = {}
        for table in table_names:
            info = {
                "row_count": fetch_all(conn, f"SELECT COUNT(*) FROM `{table}`")[0][0],
                "columns": columns.get(table, []),
                "foreign_keys": foreign_keys.get(table, []),
                "date_ranges": {},
            }
            # MIN/MAX of date columns shows how recent each table's data is,
            # which answers "was anything added after the 14-Sep-2026 export?"
            for column in info["columns"]:
                if column["type"].split("(")[0].lower() in DATE_TYPES:
                    low, high = fetch_all(
                        conn, f"SELECT MIN(`{column['name']}`), MAX(`{column['name']}`) FROM `{table}`"
                    )[0]
                    info["date_ranges"][column["name"]] = {"min": low, "max": high}
            tables[table] = info

    return {"database": schema, "tables": tables}


def _inspect_tender_crm():
    """Count what Tender CRM holds today, and how much carries a legacy key."""
    summary = {}
    for doctype, legacy_field in TENDER_SIDE.items():
        entry = {"total": frappe.db.count(doctype)}
        if legacy_field and frappe.db.has_column(doctype, legacy_field):
            entry["with_legacy_key"] = frappe.db.count(
                doctype, {legacy_field: ["is", "set"]}
            )
        entry["newest_creation"] = frappe.db.sql(
            f"SELECT MAX(creation) FROM `tab{doctype}`"
        )[0][0]
        summary[doctype] = entry
    return summary


def _json_default(value):
    """Serialise dates and decimals the standard json module cannot."""
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)
