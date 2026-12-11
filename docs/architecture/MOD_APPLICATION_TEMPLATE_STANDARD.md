# M.O.D. application template standard

This is the shared layout standard for M.O.D. application pages. The approved
desktop and mobile dashboard references determine the visual treatment; the
Account System README and existing application services determine identity,
scope, and authorization behavior.

## Template inheritance

```text
templates/base.html
└── templates/layouts/base_application.html
    ├── templates/layouts/base_public_page.html
    │   ├── Member Portal lookup (`members:portal`)
    │   └── Independent Office Account sign in
    └── templates/layouts/base_dashboard.html
        ├── General Membership dashboard (`members:dashboard`)
        ├── Independent Personal Account home (`account_system:personal_account_home`)
        └── templates/layouts/base_office_dashboard.html
            ├── Diocesan Commander pages (through chairman/layout.html)
            ├── Deanery Commander dashboard
            ├── Parish Commander dashboard
            ├── Independent Office Account home
            └── future authorized office dashboards
```

`base.html` remains the document root and supplies the global tokens and
document-level assets. Its `application_shell_styles` block is owned by
`base_application.html`; child pages must not override that block. Stylesheet
order is global tokens and base rules, the application shell, shared component
styles, then `page_styles`/`page_css`. Application templates use `page_styles`;
`page_css` remains for direct `base.html` public pages. `base_application.html` owns the responsive M.O.D.
header, brand, sidebar/drawer, main content frame, optional bottom navigation,
and footer. `base_public_page.html` uses the shared brand header and tokens and
hides the authenticated navigation on public sign-in pages. The public Member
Portal lookup explicitly uses its application-shell variant and remains a
separate, unauthenticated lookup route. Dashboards retain role navigation.
Office dashboards must use `base_office_dashboard.html` and provide
role-specific navigation from their view or presentation layer.

The `members:portal` route is a public identity lookup. It remains public and
displays only the information already returned by its view. The authenticated
`members:dashboard` route is a separate page and extends `base_dashboard.html`.
It currently uses the legacy `MemberAccount` and Django authentication link;
therefore it is not yet an integration of `account_system.PersonalAccount`.
The Account System README forbids using the legacy account model as an
operational dependency. Do not treat this dashboard as compliant Personal
Account integration. Independent Personal Account authentication now has its
own routes and protected home, but the existing General Membership Dashboard
is not yet migrated to that session or data source.

The Personal Account authentication foundation provides separate sign-in,
sign-out, and protected home routes under `/account-system/personal/`. Its home
resolves only the PersonalAccount in the independent session and displays that
PersonIdentity's Account System membership identity. It does not replace or
authorize the legacy `members:dashboard`; completing that dashboard migration
and reconnecting its existing member services remains a separate integration
task. Personal credentials are not automatically created by registration,
because the approved registration workflow does not define the member's
initial credential setup or activation process.

The independent Office Account home and sign-in pages use the shared shell.
The home view resolves the exact Office Account from its independent session.
It displays the account's appointment and scope but exposes no operational
links. Office operations must continue to call capability and appointment
scope services for every request; the shared template and its navigation do
not grant authority. Existing Chairman, Deanery, and Parish operational
dashboards continue using their existing host-platform authorization while
the independent Account System remains in its separately specified
integration phase.

## Available template blocks

- `page_title`, `page_description`: document title and visible description
- `page_heading`, `page_actions`: heading and heading-level actions
- `hero_content`, `hero_actions`: optional page hero and actions
- `breadcrumb`: optional breadcrumb component
- `sidebar_navigation`: role or page navigation groups
- `top_navigation_actions`: authorized global actions
- `dashboard_content`, `page_content`: role-specific body content
- `page_scripts`, `page_styles`: page-specific assets
- `footer_content`: optional footer content

The shell supplies defaults. A page only overrides the blocks it needs.

## Navigation and authorization

Views supply navigation groups, bottom-navigation shortcuts, profile display
data, and scope labels. These are presentation data only. Links must point to
existing routes, and protected views and services remain responsible for
authorization on every request. Do not infer or grant permissions from a
navigation item, profile label, office title, or template condition.

For office pages, retain the account identity and organizational scope already
validated by the view. Never combine a person's Personal Member Account with
an Office Account. A future Office Account dashboard must use the independent
Office Account authentication and permission services specified in
`apps/account_system/README.md`.

## Reusable components

Templates in `templates/components/mod/` provide shared branding, header,
navigation groups, profile menus, hero headers, statistics cards, content
cards, status badges, breadcrumbs, page actions, mobile shortcuts, footer,
empty states, and pagination. Use a component where its data contract fits;
keep complex workflow markup in the page template or a feature-specific
component.

The shared drawer supports an accessible close button, backdrop dismissal,
Escape-key dismissal, focus return, and keyboard focus containment on mobile.
The Diocesan Commander desktop navigation collapse remains available.

## CSS, JavaScript, and assets

- Global design tokens remain in `static/css/tokens/`: `colors.css` owns brand,
  semantic, and shell color aliases; typography, spacing, borders, shadows,
  transitions, components, layout, and responsive defaults live in their
  matching files. `layout.css` owns shared shell dimensions and z-index layers.
  Desktop dashboards use one grid track for an expanded sidebar and one
  flexible track for page content; the expanded width is capped and the
  Diocesan Commander collapse state switches that track to the compact width.
  Shell media queries use the documented breakpoint values in
  `responsive.css` (760px mobile, 1000px tablet, 420px compact mobile).
- Shared application-shell styles live in
  `static/css/layouts/mod-application-shell.css`.
- Page stylesheets own only page-specific layouts and workflow components.
  Parish, Deanery, and Diocesan sheets contain role-only additions; common
  verification and membership review styling lives in
  `membership-review-dashboard.css`.
- Shared shell interactions live in `static/js/layouts/mod-application-shell.js`.
- The repository crest is `static/images/branding/mainmodlogo.jpg`. It is a
  JPEG with the checkerboard baked into the image; do not use it as a
  transparency source. Obtain an approved transparent original before
  replacing or cleaning it.
- The available St. Theresa image is `static/images/branding/st_theresa.jpeg`.
  The shared hero uses it as a decorative, overlaid background.
- Profile initials are used when no approved profile photograph is available.

Prefer CSS custom properties from the existing token files. Keep focus states,
contrast, responsive table behavior, and mobile safe-area spacing intact. Do
not add frontend frameworks for a page-shell change.

## Creating a future page

An ordinary public page can extend `layouts/base_public_page.html`; a private
dashboard can extend `layouts/base_dashboard.html`; an authorized office
dashboard extends `layouts/base_office_dashboard.html`. Supply a page title,
content, and only the navigation destinations the view has already authorized.
Use the optional hero, breadcrumb, cards, status, empty-state, and pagination
components as appropriate. Do not copy the application header, drawer, footer,
or responsive shell into the feature template.

For a new office, first use the approved Office Registry, appointment,
authentication, permission, and scope rules. Add the dashboard destination and
its permitted navigation through the relevant view or presentation service;
the template itself must not create an office definition or authorization.

## Validation

Dashboard changes should run the relevant member, Chairman, and verification
dashboard tests, the full `apps.account_system` suite, `python manage.py check`,
`python manage.py makemigrations --check --dry-run`, and `git diff --check`.
Review desktop and narrow-mobile renders for the four current dashboard routes.
