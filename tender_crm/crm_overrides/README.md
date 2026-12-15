# crm_overrides

Everything Tender CRM changes about the behaviour of Frappe CRM and ERPNext.
`tender_crm/hooks.py` is the map of *what* is wired; this is the *why*.

## What is here

| File | What it does |
| --- | --- |
| `erpnext_link.py` | Keeps a CRM Deal and the ERPNext Quotation / Sales Order raised from it pointing at each other, and moves the deal along the pipeline as those documents are submitted. |
| `lead_import.py` | Keeps `tsi_converted_date` / `tsi_last_status_change` on CRM Lead accurate for leads worked normally, after the legacy CRM import (see `tender_crm/Import_crm_data/import_leads.py`) sets both directly from historical CSV data. |
| `client_link.py` | Stamps `CRM Organization.tsi_converted_from_lead` when "Convert to client" creates a deal from a lead, so the client's timeline (`api/client_activities.py`) keeps the lead's history. First conversion wins. |
| `territory_geo.py` | CRM Territory ↔ Country ↔ Currency/Timezone. `validate` on CRM Territory rejects a country listed twice and fills blank row currencies; `validate` on CRM Organization defaults `currency` (territory row, else country) and `tsi_timezone` (country's first zone) when blank and rejects a timezone outside the country's zones. The interactive dropdowns are the "TSI Client Territory Geo" form script (`territory_geo_schema.py`), fed by `api/territory_geo.py`. |
| `territory_access.py` / `territory_stamp.py` | Territory-based access control. A CRM user sees and edits only the clients, leads, deals and related records (contacts, tickets, project accounts, notes, tasks, calls, to-dos, comments) of the territories assigned to them, plus those territories' children. `territory_stamp.py` keeps every record's territory true (mandatory on clients and leads, copied down to everything that hangs off them); `territory_access.py` turns that field into list conditions and per-document checks. Off until **Tender CRM Settings > Enforce Territory Access** is ticked. |
| `todo.py` | A whitelisted `get_todos` endpoint the tsi-crm Tasks tab calls alongside `crm.api.activities.get_activities`, so core `ToDo` records (created by tsi-crm's existing Assign-To feature) show up next to `CRM Task`. Additive only — does not override the vendor endpoint. |
| `default_app.py` | `on_login` hook: a sign-in on the CRM hostname (`crm.tendersoftware.in`, or `tsi_crm_hosts` in site_config) lands in `/tsi-crm`; the ERP hostname keeps its own default. Needed because Frappe's `default_app` is site-wide and unchecked against permissions. |

## The gap this closes

Upstream `crm` already does half of CRM ↔ ERPNext, through its own
`ERPNext CRM Settings` single: it can create an ERPNext **Customer** when a deal
reaches a chosen status, and it stamps `crm_deal` onto a **Quotation** so the
quote knows which deal it came from.

It stops there. In particular:

- **The Sales Order has no link back to the deal.** crm derives it on demand by
  walking each order item's `prevdoc_docname` to its quotation and reading
  `crm_deal` off that. That works for one lookup inside a hook and is useless for
  a report, a list view filter, or a person looking at an order.
- **Nothing moves the deal.** A quotation can be raised and an order submitted
  while the deal sits in whatever stage someone last dragged it to, so the
  pipeline stops reflecting reality exactly when it matters most.

`erpnext_link.py` adds both, driven by switches on `Tender CRM Settings`.

## Three rules the handlers follow

**1. Submit, not save.** Every handler hangs off `on_submit`. A draft quotation
is a working document — revised, deleted, re-made — and treating one as evidence
that a deal reached proposal stage produced deals that jumped forward and then
sat there after the draft was thrown away.

**2. Forward only.** Deal status is only ever moved *later* in the pipeline,
compared by the `position` field on `CRM Deal Status` — the same number the
kanban board orders its columns by, so "forward" means what it looks like on
screen. A revised quotation against a deal already in Negotiation must not drag
it back to Proposal.

**3. Best effort, never fatal.** These handlers run inside another document's
submit. If one raised, it would abort that submit and roll back the transaction —
a broken convenience link would stop the business from taking orders. `_best_effort`
converts any failure into an Error Log entry plus a non-blocking alert. That trade
is deliberate; if you add a handler here, route it through `_best_effort` too.

## Things that will bite you

- **Status changes go through `doc.save()`, not `db.set_value`.** CRM Deal's own
  `validate` is what appends to the status change log, stamps `closed_date` and
  fills the default probability for the new status. Writing the column directly
  leaves a deal that claims to be Won with a 10% probability, no closing date, and
  no record of when it got there.

- **The link stamps go through `db.set_value`, not `doc.save()`.** The opposite
  reasoning: neither field participates in validation, the sales order is mid-submit
  and must not be re-saved from inside its own hook, and saving the deal would fire
  crm's `create_customer_in_erpnext` for no reason.

- **`ignore_permissions` on the deal save is load-bearing.** A Sales User with no
  write access to CRM Deal must still be able to submit a sales order. This is a
  system consequence of a submit, not an edit by the person who clicked it — which
  is also why every one of these changes leaves a comment on the deal.

- **Cancelling a sales order does not reopen the deal.** The stamp is cleared and a
  comment is left; the status is not touched. An order is usually re-raised the
  same week, and quietly reopening a closed deal is a bigger surprise than a stale
  status. The comment is what prompts a human to make the call.

- **`erpnext` is not a required app.** Everything here degrades to a no-op without
  it, so a CRM-only site can still run this app for the pipeline and territories
  alone. Keep it that way — guard any new erpnext import.


## Territory access control

Read `territory_access.py`'s header first; this is the short version.

- **Who is limited:** holders of CRM User / CRM Manager / Sales User / Sales Manager
  who are not System Manager or TSI CRM Global Access. HR, accounts and support users
  are untouched. A limited user with no territory assigned sees nothing.
- **Where assignments live:** User Permission rows on CRM Territory, scoped with
  `applicable_for = CRM Territory` so Frappe's own enforcement never runs ahead of the
  switch. Written from Settings > Users; a territory may have many users.
- **Rolling it out:** deploy and `bench migrate` (adds the fields, changes nothing for
  users) -> `territory_backfill.preview` -> `territory_backfill.run(confirm=True)` ->
  `preview` again (all zeros) -> tick the switch.
- **crm's owner rule:** while the switch is on, `install_crm_patch()` makes
  `crm.permissions.org_hierarchy` step aside, because Frappe ANDs permission hooks and
  a hook can only narrow. `tests/test_territory_access.py` fails if crm renames what it wraps.
- **Contacts:** visible if their client is in scope, if they are TSI staff
  (`tsi_is_employee`: a tendersoftware.* mailbox, or an email/user matching an Employee),
  or if they are an ERPNext Customer/Supplier contact. Other client-less contacts are hidden.
- **Territory tree:** descendants come from `parent_crm_territory`, not `lft`/`rgt` — on
  this site every territory has `lft = rgt = 0`, so a nested-set range query matches everything.
- **Hooks return True/False, never None:** Frappe reads a falsy `has_permission` result as a denial.
