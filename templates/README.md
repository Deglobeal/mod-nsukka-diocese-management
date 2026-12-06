# Django templates

Project-level templates are grouped by feature: `accounts/`, `admin/`, `chairman/`, `identity_cards/`, `medical/`, `members/`, `notifications/`, `public/`, `registration/` and `verification/`. App-owned templates also exist (notably notification and identity-card email templates).

Django discovers project templates from the root `templates/` directory and app templates through `APP_DIRS=True`. Views choose a template and prepare its context. Templates render supplied data and should not perform ORM queries or enforce business rules. Use Django autoescaping; do not mark user descriptions or uploads as safe without controlled sanitization.

Common composition includes `base.html`, feature layouts/partials and component templates. Static files should be included with Django's `static` template tag. When adding a page, follow the related app's naming/layout patterns and document new context behavior in that app README.
