"""Generate QR codes that link to live public membership verification."""

from io import BytesIO
from urllib.parse import urlencode, urlparse

import qrcode
from django.conf import settings
from django.urls import reverse


def build_membership_verification_url(*, uniform_id):
    """Build the legacy uniform-ID lookup URL (kept for admin QR downloads)."""
    base_url = _validated_public_base_url()

    if not isinstance(uniform_id, str) or not uniform_id.strip():
        raise ValueError("A valid membership uniform ID is required.")

    verification_path = reverse(
        "api:identity_cards:verify-membership"
    )
    query = urlencode({"identifier": uniform_id.strip().upper()})
    return f"{base_url}{verification_path}?{query}"


def generate_membership_qr_png(*, uniform_id):
    """Return a QR-code PNG as bytes; do not store it or embed private data."""
    return _generate_png_for_identifier(identifier=uniform_id)


def generate_card_verification_qr_png(*, verification_token):
    """Build a card-specific QR credential for the rendered public profile."""
    base_url = _validated_public_base_url()
    url = f"{base_url}{reverse('identity_cards_web:public-membership-profile', kwargs={'verification_token': verification_token})}"
    return _generate_png_for_url(url=url)


def _generate_png_for_identifier(*, identifier):
    verification_url = build_membership_verification_url(uniform_id=identifier)
    return _generate_png_for_url(url=verification_url)


def _validated_public_base_url():
    base_url = getattr(settings, "PUBLIC_BASE_URL", "").strip().rstrip("/")
    if not base_url:
        raise ValueError("PUBLIC_BASE_URL must be configured before generating QR codes.")
    parsed = urlparse(base_url)
    if (
        parsed.scheme not in {"https", "http"}
        or not parsed.netloc
        or parsed.username
        or parsed.password
        or parsed.query
        or parsed.fragment
        or parsed.path not in {"", "/"}
    ):
        raise ValueError("PUBLIC_BASE_URL must be a valid HTTP(S) origin without a path.")
    if parsed.scheme != "https" and parsed.hostname not in {"localhost", "127.0.0.1", "::1"}:
        raise ValueError("PUBLIC_BASE_URL must use HTTPS except for local development.")
    if parsed.hostname == "your-public-domain.example":
        raise ValueError("Replace the example PUBLIC_BASE_URL with your real domain.")
    return base_url


def _generate_png_for_url(*, url):
    qr = qrcode.QRCode(
        version=None,
        error_correction=qrcode.constants.ERROR_CORRECT_M,
        box_size=10,
        border=4,
    )
    qr.add_data(url)
    qr.make(fit=True)
    image = qr.make_image(fill_color="black", back_color="white")
    output = BytesIO()
    image.save(output, format="PNG")
    return output.getvalue()
