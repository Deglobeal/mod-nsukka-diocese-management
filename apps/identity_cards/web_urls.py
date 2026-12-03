from django.urls import path

from apps.identity_cards.views.membership_identity_records_view import membership_identity_records

from apps.identity_cards.views.membership_card_dashboard_view import (
    membership_card_dashboard,
)
from apps.identity_cards.views.membership_card_preview_view import (
    membership_card_preview_pdf,
)
from apps.identity_cards.views.membership_card_lifecycle_view import (
    membership_card_lifecycle,
)
from apps.identity_cards.views.public_membership_profile_view import (
    public_membership_profile,
    public_membership_photo,
)

app_name = "identity_cards_web"

urlpatterns = [
    path("verify/<uuid:verification_token>/", public_membership_profile, name="public-membership-profile"),
    path("verify/<uuid:verification_token>/photo/", public_membership_photo, name="public-membership-photo"),
    path("membership-identities/", membership_identity_records, name="membership-identities"),
    path("cards/<int:card_id>/preview.pdf", membership_card_preview_pdf, name="card-preview"),
    path("cards/<int:card_id>/lifecycle/", membership_card_lifecycle, name="card-lifecycle"),
    path("", membership_card_dashboard, name="dashboard"),
]
