import time
import uuid

from django.shortcuts import render
from django.views.decorators.http import require_http_methods

from apps.core.forms.public_contact_form import PublicContactForm
from apps.core.services.institutional_branding import INSTITUTIONAL_BRANDING
from apps.notifications.models import EmailNotification
from apps.notifications.services.public_contact import queue_public_contact_message


CONTACT_SESSION_KEY = "public_contact_submission_key"
CONTACT_LAST_SENT_KEY = "public_contact_last_queued_at"
CONTACT_COOLDOWN_SECONDS = 60


def _contact_context(*, form, submission_queued=False):
    return {
        "form": form,
        "submission_queued": submission_queued,
        "public_contact": {
            "email": INSTITUTIONAL_BRANDING["email"],
            "telegram": INSTITUTIONAL_BRANDING["telegram"],
            "telegram_url": INSTITUTIONAL_BRANDING["telegram_url"],
            "headquarters": INSTITUTIONAL_BRANDING["headquarters"],
        },
    }


@require_http_methods(["GET", "POST"])
def contact_page(request):
    if CONTACT_SESSION_KEY not in request.session:
        request.session[CONTACT_SESSION_KEY] = str(uuid.uuid4())
    submission_key = request.session[CONTACT_SESSION_KEY]

    if request.method == "POST":
        form = PublicContactForm(request.POST)
        if form.is_valid():
            if str(form.cleaned_data["submission_key"]) != submission_key:
                form.add_error(None, "This form expired. Please review and submit it again.")
            elif request.session.get(CONTACT_LAST_SENT_KEY, 0) > time.time() - CONTACT_COOLDOWN_SECONDS:
                form.add_error(None, "Please wait a moment before sending another message.")
            else:
                notification, _created = queue_public_contact_message(
                    form=form,
                    submission_key=submission_key,
                )
                if notification.status == EmailNotification.Status.QUEUED:
                    request.session[CONTACT_LAST_SENT_KEY] = time.time()
                    request.session[CONTACT_SESSION_KEY] = str(uuid.uuid4())
                    queued_form = PublicContactForm(
                        initial={"submission_key": request.session[CONTACT_SESSION_KEY]}
                    )
                    return render(
                        request,
                        "public/contact.html",
                        _contact_context(form=queued_form, submission_queued=True),
                    )
                form.add_error(None, "We could not queue your message. Please try again later.")
    else:
        form = PublicContactForm(initial={"submission_key": submission_key})

    return render(request, "public/contact.html", _contact_context(form=form))
