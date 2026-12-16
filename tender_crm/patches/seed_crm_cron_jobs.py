# Thin wrapper over tender_crm.setup.seed_cron_jobs. Also called from install.py,
# since a fresh install skips patches. Safe to re-run: it only creates missing jobs.

from tender_crm.setup import seed_cron_jobs


def execute():
    seed_cron_jobs()
