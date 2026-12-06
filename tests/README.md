# Tests

Most Django tests live beside the app code under `apps/<app>/tests/`. These cover models, services, views/APIs, permissions and structural conventions. Run the Django suite with PostgreSQL:

```bash
python manage.py test
python manage.py test apps.verification
python manage.py test apps.chairman.tests.test_diocesan_events
```

The root `tests/js/` directory contains Node tests for browser-side registration camera, framing, constraints and image-processing behavior:

```bash
node --test tests/js/*.test.mjs
```

Do not use production credentials or data for tests. Create isolated test fixtures and test denied access as well as successful paths. Structural tests may enforce architectural conventions such as one model per file.
