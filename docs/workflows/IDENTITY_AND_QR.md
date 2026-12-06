# Membership identity, cards and QR workflows

## Identity allocation

Membership approval creates or links a member through verification and members services. The identity-cards app allocates durable membership identity values using sequence models and allocation services. Official identity records, card status and office identity are distinct concepts; preserve that distinction when modifying allocation or reissue behavior.

## Card issuance and lifecycle

The authenticated identity-card dashboard scopes eligible members to an active Diocesan Chairman appointment. Authorized staff issue cards through the service and API. The card records status/history, can be previewed as PDF and can transition through its implemented lifecycle. Issuance authority and eligibility are checked server-side; hiding a button is not an authorization control.

## Public membership QR

Public verification uses a membership verification token and a limited public profile. Card/member photos are served through a dedicated access route using card QR-token verification; a numeric member/card identifier alone is not the intended photo authorization. Keep public responses minimal and rate limiting enabled.

## Medical QR

Medical access is implemented separately in the medical app. Its QR identifies a revocable/expiring medical access token and opens a restricted emergency profile path; access events are recorded. It is not the public membership QR and must not reveal medical details on public identity pages.

Do not log or share raw QR URLs/tokens. Follow token expiry, rate limiting and access logging behavior when changing either flow.
