# Read-only connection helper for the legacy TSI CRM's MariaDB/MySQL database.
#
# Shared by the discovery and gap-report scripts in this folder. It exists so
# that credentials live in exactly one place and are never hardcoded or
# committed: they are read from the site's site_config.json (or the bench's
# common_site_config.json) under the key `legacy_crm_db`:
#
#   "legacy_crm_db": {
#       "host": "127.0.0.1",
#       "port": 3307,
#       "user": "<read-only user>",
#       "password": "<password>",
#       "database": "admin_tscrm"
#   }
#
# The old server is typically reachable only through SSH, so open a tunnel on
# the bench first and point host/port at the local end of it:
#
#   ssh -N -L 3307:127.0.0.1:3306 <ssh user>@<old server ip>
#
# Safety: every session is forced READ ONLY at the server, so even a mistaken
# query or a over-privileged account cannot change the old CRM's data.

from contextlib import contextmanager

import frappe

CONF_KEY = "legacy_crm_db"


def _load_driver():
    """Return a DB-API module, preferring pymysql and falling back to MySQLdb.

    Frappe benches ship one or the other depending on version, so neither is
    assumed.
    """
    try:
        import pymysql

        return pymysql
    except ImportError:
        import MySQLdb

        return MySQLdb


@contextmanager
def legacy_connection():
    """Yield a read-only connection to the legacy CRM database.

    Raises a clear error if `legacy_crm_db` is missing from site config rather
    than falling through to a confusing connection failure.
    """
    conf = frappe.conf.get(CONF_KEY)
    required = ("host", "user", "password", "database")
    if not conf or any(not conf.get(key) for key in required):
        frappe.throw(
            f"Missing `{CONF_KEY}` in site_config.json "
            f"(needs: {', '.join(required)}; optional: port). "
            "See the header of Import_crm_data/legacy_db.py."
        )

    driver = _load_driver()
    connection = driver.connect(
        host=conf["host"],
        port=int(conf.get("port") or 3306),
        user=conf["user"],
        password=conf["password"],
        database=conf["database"],
        charset="utf8mb4",
        connect_timeout=15,
    )
    try:
        cursor = connection.cursor()
        # Enforced by the server: any write attempt now fails.
        cursor.execute("SET SESSION TRANSACTION READ ONLY")
        cursor.close()
        yield connection
    finally:
        connection.close()


def fetch_all(connection, sql, params=None):
    """Run a SELECT and return all rows as a list of tuples."""
    cursor = connection.cursor()
    try:
        cursor.execute(sql, params or ())
        return list(cursor.fetchall())
    finally:
        cursor.close()
