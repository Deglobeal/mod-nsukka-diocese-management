# Organization and leadership workflows

## Organization hierarchy

The implemented records form **Diocese → Deaneries → Parishes → Stations**:

- `Diocese` is the top-level organization.
- Each `Deanery` belongs to a diocese.
- Each `Parish` belongs to a deanery.
- Each `Station` belongs to a parish.

The organization app models and management views enforce these parent relationships. The repository migration history includes a data migration constraining this installation to the Nsukka diocese; do not assume multi-diocese product behavior without inspecting that constraint and related services.

## Authority and appointments

An authenticated user account is not itself an office appointment. `accounts.OfficeAssignment` carries a role and organizational scope. Appointment services and identity-card office appointment records provide additional leadership lifecycle state and identity activation.

- Django superusers manage initial/bootstrap operations and explicit administrative decisions.
- Diocesan Chairman authority depends on a current active Diocesan Chairman appointment and account checks implemented by the relevant service/view. In particular, event management applies this check.
- Diocesan and deanery authorities manage only operations for which their appointment and scope are verified.
- Parish Chairman and Parish Administrator operations are scoped to the assigned parish.
- Parish chaplain and deanery/parish chairman appointments are managed by the corresponding chairman services and views. Appointment replacement/transition is recorded.

The implementation has several related appointment concepts (`OfficeAssignment`, identity-card `OfficeAppointment`, reserved offices and parish chaplain appointment). Do not treat them as interchangeable; inspect the flow being changed.

## Initial leadership and account activation

Initial chairman appointment/activation has dedicated admin views and forms. A superuser establishes the first Diocesan Chairman and can issue activation; the officeholder accepts a time-limited link, establishes account credentials, and may need to complete a transition task. Parish chairman account setup uses a one-time setup link. Activation links must be handled as secrets.

See the `chairman`, `identity_cards`, `accounts` and `organizations` app guides for implementation details.
