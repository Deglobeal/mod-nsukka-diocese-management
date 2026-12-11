from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied
from django.db.models import Q
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from apps.account_system.models import OrganizationalUnit
from apps.announcements.forms import AnnouncementForm
from apps.announcements.models import Announcement
from apps.accounts.services.office_authorization import authorize_diocese_chairman
from apps.chairman.navigation import diocesan_dashboard_shell_context
from apps.organizations.models import Diocese


def _dashboard_context(request):
    diocese_ids = authorize_diocese_chairman(user=request.user)
    context = diocesan_dashboard_shell_context(
        request,
        active_section="announcements",
        active_path="announcements",
    )
    context.update({
        "page_title": "Announcements & News",
        "page_description": "Create, preview, schedule, and publish official Diocese announcements.",
        "authorized_diocese_ids": diocese_ids,
    })
    return context


def _account_unit_ids(diocese_ids):
    codes = tuple(
        Diocese.objects.filter(pk__in=diocese_ids).values_list("code", flat=True)
    )
    roots = OrganizationalUnit.objects.filter(
        unit_type=OrganizationalUnit.UnitType.DIOCESE,
        code__in=codes,
    )
    deaneries = OrganizationalUnit.objects.filter(
        unit_type=OrganizationalUnit.UnitType.DEANERY,
        parent__in=roots,
    )
    parishes = OrganizationalUnit.objects.filter(
        unit_type=OrganizationalUnit.UnitType.PARISH,
        parent__in=deaneries,
    )
    return tuple(roots.values_list("pk", flat=True)) + tuple(
        deaneries.values_list("pk", flat=True)
    ) + tuple(parishes.values_list("pk", flat=True))


def _manageable_announcements(diocese_ids):
    return Announcement.objects.filter(
        Q(audience=Announcement.Audience.EVERYONE)
        | Q(audience=Announcement.Audience.OFFICE_ROLE)
        | Q(target_diocese_id__in=diocese_ids)
        | Q(target_deanery__diocese_id__in=diocese_ids)
        | Q(target_parish__deanery__diocese_id__in=diocese_ids)
        | Q(target_account_unit_id__in=_account_unit_ids(diocese_ids))
    ).distinct()


@login_required
def announcement_list(request):
    context = _dashboard_context(request)
    context["announcements"] = _manageable_announcements(
        context["authorized_diocese_ids"]
    ).select_related(
        "target_diocese", "target_deanery", "target_parish",
        "target_account_unit", "target_office", "author", "published_by",
    )
    return render(request, "announcements/list.html", context)


def _form_context(request, *, announcement=None, preview=None, form=None):
    context = _dashboard_context(request)
    context.update({
        "announcement": announcement,
        "preview_announcement": preview,
        "form": form,
        "is_create": announcement is None,
    })
    return context


@login_required
def announcement_create(request):
    dashboard = _dashboard_context(request)
    if request.method == "POST":
        form = AnnouncementForm(
            request.POST,
            authorized_diocese_ids=dashboard["authorized_diocese_ids"],
        )
        if form.is_valid():
            candidate = form.save(commit=False)
            candidate.author = request.user
            if request.POST.get("action") == "preview":
                return render(
                    request,
                    "announcements/form.html",
                    _form_context(request, preview=candidate, form=form),
                )
            candidate.save()
            messages.success(request, "Draft announcement saved.")
            return redirect("chairman:announcements")
    else:
        form = AnnouncementForm(
            authorized_diocese_ids=dashboard["authorized_diocese_ids"],
        )
    return render(
        request,
        "announcements/form.html",
        _form_context(request, form=form),
    )


@login_required
def announcement_edit(request, pk):
    dashboard = _dashboard_context(request)
    announcement = get_object_or_404(
        _manageable_announcements(dashboard["authorized_diocese_ids"]),
        pk=pk,
    )
    if announcement.status == Announcement.Status.ARCHIVED:
        raise PermissionDenied("Archived announcements are read-only.")
    if request.method == "POST":
        form = AnnouncementForm(
            request.POST,
            instance=announcement,
            authorized_diocese_ids=dashboard["authorized_diocese_ids"],
        )
        if form.is_valid():
            candidate = form.save(commit=False)
            if request.POST.get("action") == "preview":
                return render(
                    request,
                    "announcements/form.html",
                    _form_context(request, announcement=announcement,
                                  preview=candidate, form=form),
                )
            candidate.save()
            messages.success(request, "Announcement changes saved.")
            return redirect("chairman:announcements")
    else:
        form = AnnouncementForm(
            instance=announcement,
            authorized_diocese_ids=dashboard["authorized_diocese_ids"],
        )
    return render(
        request,
        "announcements/form.html",
        _form_context(request, announcement=announcement, form=form),
    )


@login_required
@require_POST
def announcement_action(request, pk, action):
    dashboard = _dashboard_context(request)
    announcement = get_object_or_404(
        _manageable_announcements(dashboard["authorized_diocese_ids"]),
        pk=pk,
    )
    if action == "publish":
        if announcement.status == Announcement.Status.ARCHIVED:
            raise PermissionDenied("Archived announcements cannot be published.")
        announcement.publish(actor=request.user)
        messages.success(request, "Announcement published.")
    elif action == "unpublish":
        if announcement.status != Announcement.Status.PUBLISHED:
            raise PermissionDenied("Only published announcements can be unpublished.")
        announcement.unpublish()
        messages.success(request, "Announcement unpublished and saved as a draft.")
    elif action == "archive":
        if announcement.status == Announcement.Status.ARCHIVED:
            raise PermissionDenied("This announcement is already archived.")
        announcement.archive()
        messages.success(request, "Announcement archived.")
    else:
        raise PermissionDenied("Unsupported announcement action.")
    return redirect(reverse("chairman:announcements"))
