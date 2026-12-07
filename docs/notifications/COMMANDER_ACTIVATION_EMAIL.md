# Commander account activation email

Commander activation uses the existing Gmail API email outbox. Issuing the
activation from Django Admin creates the inactive linked account, hashed
single-use activation, and idempotent email notification in one transaction.
After commit, the application immediately attempts Gmail delivery; queued,
failed, and uncertain outcomes remain visible for follow-up. Gmail acceptance
is not proof of inbox delivery.

## Production configuration

Set these Vercel Production environment variables:

```text
PUBLIC_BASE_URL=https://modnsukkadiocese.vercel.app
GMAIL_OAUTH_CREDENTIALS_JSON=<existing production secret>
GMAIL_OAUTH_TOKEN_JSON=<existing production secret>
```

The two Gmail values must remain Vercel secrets and must never be copied into
source, logs, database records, or support output. Production forces the
existing Gmail API transport on. `PUBLIC_BASE_URL` is read from the
environment, normalized for trailing slashes, and must be the canonical HTTPS
origin above. Localhost, request Host headers, and Vercel preview domains are
not used to build Commander activation URLs.

Local development may use `PUBLIC_BASE_URL=http://localhost:8000` (or
`http://127.0.0.1:8000`) while Django `DEBUG` is enabled. Configure the local
Gmail OAuth environment or keep the outbox in its queued state; do not use
real recipients for test sends.

## Token and delivery behavior

The raw activation token is derived in memory from the persisted activation
record and the application secret key. Only its SHA-256 digest is stored.
Neither the Gmail outbox context nor SMS/WhatsApp notification bodies contain
the raw token. The Gmail message is rendered at send time so a manual retry
can recreate the same token without creating another account, appointment,
activation, or outbox notification.

The activation becomes usable and its 48-hour expiry begins only after Gmail
accepts the message. Transient errors use the outbox retry policy. Permanent
failures can be retried by a superuser from the First Commander Account
Activation page after fixing the configuration. An uncertain send outcome is
put in administrator review and is not automatically resent because Gmail may
already have accepted it.

The admin page distinguishes account creation, queued email, Gmail acceptance,
failure, uncertain outcome, expiration, and successful account activation.
Activation links and passwords are never displayed in admin listings. To
activate, the appointed member must open the single-use link, accept the
appointment, choose a unique username, and set a valid password.

No deployment environment is changed by updating this documentation or the
application source. Configure the Vercel Production variables separately and
deploy the code before issuing the Commander activation.
