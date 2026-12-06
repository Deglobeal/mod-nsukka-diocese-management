# API and URL map

The root URL configuration is `config/urls.py`; app URL modules define route suffixes. This table lists implemented URL groups. It is a navigation map, not a complete request/response schema; inspect the view and its tests before integrating a client.

| Prefix | Routes / role |
| --- | --- |
| `/` | Public home |
| `/admin/` | Django admin; special bootstrap/appointment admin actions are mounted under `/admin/` |
| `/members/` | Registration, member portal, communications settings and registration documents |
| `/accounts/` | Login/logout, account recovery and security, parish chairman setup |
| `/chairman/` | Chairman dashboard, directory, leadership, audit, notifications, event management and news/announcement management |
| `/news/` | Public news/announcement archive, detail pages and eligible event feed entries |
| `/events/` | Public event index, event details and event poster/gallery media |
| `/organizations/` | Organization management |
| `/verification/` | Membership review dashboards, application detail/evidence and parish member directory |
| `/identity-cards/` | Card dashboard, public membership profile, card lifecycle and identity records |
| `/medical/` | Own medical profile, protected attachments and token-based emergency profile |
| `/notifications/` | Sponsor response and protected email-outbox cron |
| `/cron/diocesan-events/` | Protected scheduled event and news publication endpoint |
| `/api/transfers/` | Transfer submission, review queue and reviews |
| `/api/identity-cards/` | Membership verification, card issue and QR download endpoints |
| `/api/verification/` | Application submission, evidence and review API endpoints |

## Authentication and permissions

Django session authentication protects web workflows. REST Framework defaults to authenticated write access with read-only anonymous access unless a view defines more specific permission classes. An authenticated user must still satisfy office appointment and organizational scope checks where required. Superuser status does not automatically replace an active chairman appointment for event and news management.

Public endpoints include event and public news views and limited membership verification. Medical QR access is a separate token-protected route and must not be treated as general public membership information. Read [security](../security/README.md), plus the relevant app README and tests before changing route access.

## URL names

Namespaces include `accounts`, `chairman`, `public_events`, `public_news`, `identity_cards`, `identity_cards_web`, `verification`, `membership_review_dashboard`, `medical`, `members`, `notifications`, `organizations`, `transfers` and `api`. App URL lists may have empty routes if functionality is mounted elsewhere or not implemented.
