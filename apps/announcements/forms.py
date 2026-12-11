from django import forms

from apps.account_system.models import OfficeDefinition, OrganizationalUnit
from apps.announcements.models import Announcement
from apps.organizations.models import Deanery, Diocese, Parish


class AnnouncementForm(forms.ModelForm):
    scope_target = forms.ChoiceField(
        required=False,
        label="Audience target",
        help_text="Choose a Diocese, Deanery, Parish, office, or supported role.",
    )

    class Meta:
        model = Announcement
        fields = (
            "title",
            "message",
            "details",
            "priority",
            "audience",
            "publication_start",
            "expires_at",
        )
        widgets = {
            "message": forms.Textarea(attrs={"rows": 3}),
            "details": forms.Textarea(attrs={"rows": 5}),
            "publication_start": forms.DateTimeInput(attrs={"type": "datetime-local"}),
            "expires_at": forms.DateTimeInput(attrs={"type": "datetime-local"}),
        }

    def __init__(self, *args, authorized_diocese_ids=(), **kwargs):
        super().__init__(*args, **kwargs)
        diocese_ids = tuple(authorized_diocese_ids)
        self.authorized_diocese_ids = diocese_ids
        choices = [("", "Select a target")]

        for diocese in Diocese.objects.filter(pk__in=diocese_ids):
            choices.append((f"legacy:diocese:{diocese.pk}", f"Diocese · {diocese.name}"))
        for deanery in Deanery.objects.filter(diocese_id__in=diocese_ids).select_related("diocese"):
            choices.append((f"legacy:deanery:{deanery.pk}", f"Deanery · {deanery.name}"))
        for parish in Parish.objects.filter(deanery__diocese_id__in=diocese_ids).select_related("deanery"):
            choices.append((f"legacy:parish:{parish.pk}", f"Parish · {parish.name}"))

        account_dioceses = list(
            OrganizationalUnit.objects.filter(
                unit_type=OrganizationalUnit.UnitType.DIOCESE,
                code__in=Diocese.objects.filter(pk__in=diocese_ids).values("code"),
                is_active=True,
            )
        )
        account_deaneries = list(
            OrganizationalUnit.objects.filter(
                unit_type=OrganizationalUnit.UnitType.DEANERY,
                parent__in=account_dioceses,
                is_active=True,
            )
        )
        account_parishes = OrganizationalUnit.objects.filter(
            unit_type=OrganizationalUnit.UnitType.PARISH,
            parent__in=account_deaneries,
            is_active=True,
        )
        for unit in [*account_dioceses, *account_deaneries, *account_parishes]:
            choices.append((f"account:unit:{unit.pk}", f"{unit.get_unit_type_display()} · {unit.name} (Account System)"))

        for value, label in Announcement.LegacyRole.choices:
            choices.append((f"legacy:role:{value}", f"Role · {label}"))
        for office in OfficeDefinition.objects.filter(is_active=True):
            choices.append((f"account:office:{office.pk}", f"Office · {office.title}"))
        self.fields["scope_target"].choices = choices

        if not self.is_bound and self.instance.pk:
            self.initial["scope_target"] = self._encoded_current_target()

        self.fields["publication_start"].input_formats = [
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%d %H:%M:%S",
        ]
        self.fields["expires_at"].input_formats = [
            "%Y-%m-%dT%H:%M",
            "%Y-%m-%d %H:%M:%S",
        ]

    def _encoded_current_target(self):
        instance = self.instance
        if instance.target_diocese_id:
            return f"legacy:diocese:{instance.target_diocese_id}"
        if instance.target_deanery_id:
            return f"legacy:deanery:{instance.target_deanery_id}"
        if instance.target_parish_id:
            return f"legacy:parish:{instance.target_parish_id}"
        if instance.target_account_unit_id:
            return f"account:unit:{instance.target_account_unit_id}"
        if instance.target_role:
            return f"legacy:role:{instance.target_role}"
        if instance.target_office_id:
            return f"account:office:{instance.target_office_id}"
        return ""

    def clean(self):
        cleaned = super().clean()
        self.instance.target_diocese = None
        self.instance.target_deanery = None
        self.instance.target_parish = None
        self.instance.target_account_unit = None
        self.instance.target_role = ""
        self.instance.target_office = None
        audience = cleaned.get("audience")
        target = cleaned.get("scope_target", "")

        if audience == Announcement.Audience.EVERYONE:
            if target:
                self.add_error("scope_target", "Everyone does not need a target.")
            return cleaned
        if not target:
            self.add_error("scope_target", "Select a target for this audience.")
            return cleaned

        bits = target.split(":", 2)
        if len(bits) != 3:
            self.add_error("scope_target", "Select a valid audience target.")
            return cleaned
        target_system, target_kind, target_pk = bits
        expected_kind = audience

        if audience in {
            Announcement.Audience.DIOCESE,
            Announcement.Audience.DEANERY,
            Announcement.Audience.PARISH,
        }:
            if target_system == "legacy" and target_kind == expected_kind:
                model = {
                    Announcement.Audience.DIOCESE: Diocese,
                    Announcement.Audience.DEANERY: Deanery,
                    Announcement.Audience.PARISH: Parish,
                }[audience]
                filters = {"pk": target_pk}
                if audience == Announcement.Audience.DIOCESE:
                    filters["pk__in"] = tuple(
                        Diocese.objects.filter(pk__in=self.authorized_diocese_ids).values_list("pk", flat=True)
                    )
                elif audience == Announcement.Audience.DEANERY:
                    filters["diocese_id__in"] = self.authorized_diocese_ids
                else:
                    filters["deanery__diocese_id__in"] = self.authorized_diocese_ids
                obj = model.objects.filter(**filters).first()
                if obj is not None:
                    setattr(self.instance, f"target_{audience}", obj)
                    return cleaned
            elif target_system == "account" and target_kind == "unit":
                unit = OrganizationalUnit.objects.filter(pk=target_pk, is_active=True).first()
                if unit and unit.unit_type == audience and self._account_unit_in_scope(unit):
                    self.instance.target_account_unit = unit
                    return cleaned
        elif audience == Announcement.Audience.OFFICE_ROLE:
            if (
                target_system == "legacy"
                and target_kind == "role"
                and target_pk in dict(Announcement.LegacyRole.choices)
            ):
                self.instance.target_role = target_pk
                return cleaned
            if target_system == "account" and target_kind == "office":
                office = OfficeDefinition.objects.filter(pk=target_pk, is_active=True).first()
                if office:
                    self.instance.target_office = office
                    return cleaned

        self.add_error("scope_target", "The selected target is not available for this audience.")
        return cleaned

    def _account_unit_in_scope(self, unit):
        root = unit
        while root.parent_id:
            root = root.parent
        return root.code in set(
            Diocese.objects.filter(pk__in=self.authorized_diocese_ids)
            .values_list("code", flat=True)
        )

    def save(self, commit=True):
        announcement = super().save(commit=False)
        if commit:
            announcement.save()
            self.save_m2m()
        return announcement
