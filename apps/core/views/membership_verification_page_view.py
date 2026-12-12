from django.shortcuts import render
from django.urls import reverse
from django.views.decorators.http import require_GET


@require_GET
def membership_verification_page(request):
    return render(
        request,
        "public/verify.html",
        {
            "verification_api_url": reverse("api:identity_cards:verify-membership"),
            "initial_identifier": request.GET.get("identifier", "")[:80],
        },
    )
