# Audit

**Purpose:** Append-only history for selected consequential domain actions.

**Business functionality:** Stores action, actor/name snapshot, target content type/object ID, diocese/deanery/parish scope, metadata and timestamp.

**Important code:** `models/audit_event.py`; business apps create entries through their service workflows. This app has no public API routes.

**Models and relationships:** `AuditEvent` links to auth user (nullable), Django ContentType, Diocese and optional Deanery/Parish. The target uses a generic content type/object ID rather than a foreign key to every domain model.

**Views/services/forms:** No dedicated view, selector, business service or form is currently implemented; access is surfaced through chairman workflow/dashboard code.

**Routes:** No app routes.

**Authorization:** Audit display is restricted by the consuming chairman view and organizational scope.

**Templates/assets:** Chairman audit-history templates are in project `templates/chairman/`.

**Dependencies:** Django contenttypes/auth and organizations; written by verification, chairman, identity and account workflows.

**Rules/security:** Model and queryset block ordinary updates/deletes. Metadata must contain only necessary operational details—never raw credentials, tokens, medical content or full identity evidence.

**Tests:** `apps/audit/tests/`; run `python manage.py test apps.audit`.

**Limitations:** Audit coverage is workflow-specific, not a guaranteed record of every database mutation. Add events intentionally when implementing consequential actions.
