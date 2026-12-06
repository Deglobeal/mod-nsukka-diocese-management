# Contributing

This guide describes the repository's current contribution expectations. When an existing team or organization policy is more specific, follow that policy and update this file when the agreed convention changes.

## Before editing

- Inspect `git status --short --branch` and `git diff`. Preserve existing changes; do not reset, stash, overwrite or include another contributor's work without agreement.
- Read the relevant app README, architecture guide and workflow documentation.
- Work on a focused branch. Suggested names: `feat/<short-topic>`, `fix/<short-topic>`, `docs/<short-topic>`, `refactor/<short-topic>`.
- Confirm the requested behavior and approval authority with the product owner when unclear. Do not silently change a business rule.

## Implementation rules

- PostgreSQL is required in development, CI and production. Do not add SQLite settings or database fallbacks.
- Keep one Django model class per file under an app's `models/` package. Update `models/__init__.py` exports as needed.
- Put domain operations and transaction boundaries in services. Put read query composition in selectors. Views handle request authorization and prepare page/API context; templates render HTML.
- Presentation models under `frontend/` must not reproduce ORM access, permission rules, validation, state transitions or other backend business rules.
- Keep permission checks at the server boundary and enforce the same rules in service entry points where those operations can be called outside the view.
- Add or update tests when changing behavior. Follow the applicable app test patterns and cover authorization and failure cases.
- Do not add member records, secrets, real contact details or private uploaded files to fixtures, screenshots or commits.

## Database and migrations

- Generate migrations with Django and review the migration code before applying it.
- Use `python manage.py makemigrations --check --dry-run` to identify model changes without migration files.
- Test migrations against a disposable PostgreSQL database.
- Never run destructive database operations or apply migrations to production without explicit authorization. Production data modifications require explicit authorization.
- Do not manually edit an already-applied migration to change its effect.

## Before a pull request

Run the relevant checks locally with a non-production PostgreSQL configuration:

```bash
python manage.py check
python manage.py makemigrations --check --dry-run
python manage.py test
node --test tests/js/*.test.mjs
```

If a check is not relevant or cannot run, say why in the PR. Do not claim a check passed unless it ran successfully.

## Commits and pull requests

Use a clear, scoped commit subject. Existing repository subjects use forms such as `feat: ...` and `fix: ...`; use `docs: ...` for documentation-only changes. Keep commits focused.

A pull request should describe the user-visible or operational change, the reason, any schema or environment changes, the authorization/business rules affected, and the checks run. Include screenshots for meaningful UI changes where useful. Request review from the responsible maintainers and resolve review feedback before merge.

Code review should check correctness, permissions, privacy, migration reversibility and consistency with existing workflows—not only formatting.

## Release and production safety

Do not deploy without explicit approval. Do not change production environment settings or data without explicit approval. Migrations in this project may be run by the production Vercel build; review deployment behavior and coordinate before merging schema changes that could affect live traffic.
