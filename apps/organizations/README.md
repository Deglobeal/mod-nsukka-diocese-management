# Organizations

**Purpose:** Diocese and subordinate organizational records and organization management.

**Business functionality:** Maintain Diocese, Deanery, Parish and Station hierarchy; provide scoped management interface and Django admin integration.

**Important code:** Models `models/diocese.py`, `deanery.py`, `parish.py`, `station.py`; `management_views.py`, `management_forms.py`; selectors/services packages are currently empty.

**Models and relationships:** Diocese owns Deaneries; Deanery belongs to Diocese and owns Parishes; Parish belongs to Deanery and owns Stations. Members and office/audit/event records reference these organizations.

**Views/forms:** `organization_management` selects permitted scope and renders the management view. Admin registers hierarchy models.

**Routes:** `/organizations/` is organization management. Chairman directory/create routes are separately implemented in chairman app.

**Authorization:** Management requires login and organizational scope from a valid office assignment. Parent-child relationships are validated.

**Templates/assets:** `templates/organizations/manage.html`; page CSS is in static.

**Dependencies:** accounts for assignment scope; members, verification, chairman, audit, identity_cards and medical reference organization records.

**Business rules:** Maintain Diocese → Deanery → Parish → Station consistency. Current migration history limits seeded/allowed installation to Nsukka; do not assume cross-diocese use.

**Tests:** `apps/organizations/tests/`; run `python manage.py test apps.organizations`.

**Limitations:** Selector/service package stubs exist but management logic currently resides in module-level view/form code. Follow existing patterns unless an authorized refactor is requested.
