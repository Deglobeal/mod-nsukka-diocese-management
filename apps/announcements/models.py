from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


class Announcement(models.Model):
    class Priority(models.TextChoices):
        NORMAL = "normal", "Normal"
        IMPORTANT = "important", "Important"
        URGENT = "urgent", "Urgent"

    class Audience(models.TextChoices):
        EVERYONE = "everyone", "Everyone"
        DIOCESE = "diocese", "Diocese"
        DEANERY = "deanery", "Deanery"
        PARISH = "parish", "Parish"
        OFFICE_ROLE = "office_role", "Office or role"

    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        ARCHIVED = "archived", "Archived"

    class LegacyRole(models.TextChoices):
        DIOCESE_ADMIN = "diocese_admin", "Diocesan Commander"
        DEANERY_ADMIN = "deanery_admin", "Deanery Commander"
        PARISH_ADMIN = "parish_admin", "Parish Commander"

    title = models.CharField(max_length=180)
    message = models.TextField()
    details = models.TextField(blank=True)
    priority = models.CharField(
        max_length=12,
        choices=Priority.choices,
        default=Priority.NORMAL,
        db_index=True,
    )
    audience = models.CharField(
        max_length=20,
        choices=Audience.choices,
        default=Audience.EVERYONE,
        db_index=True,
    )
    target_diocese = models.ForeignKey(
        "organizations.Diocese",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="announcements",
    )
    target_deanery = models.ForeignKey(
        "organizations.Deanery",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="announcements",
    )
    target_parish = models.ForeignKey(
        "organizations.Parish",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="announcements",
    )
    target_account_unit = models.ForeignKey(
        "account_system.OrganizationalUnit",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="announcements",
    )
    target_role = models.CharField(
        max_length=30,
        choices=LegacyRole.choices,
        blank=True,
    )
    target_office = models.ForeignKey(
        "account_system.OfficeDefinition",
        on_delete=models.PROTECT,
        null=True,
        blank=True,
        related_name="announcements",
    )
    publication_start = models.DateTimeField(default=timezone.now)
    expires_at = models.DateTimeField(null=True, blank=True)
    status = models.CharField(
        max_length=12,
        choices=Status.choices,
        default=Status.DRAFT,
        db_index=True,
    )
    author = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.PROTECT,
        related_name="authored_diocesan_announcements",
    )
    published_by = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="published_diocesan_announcements",
    )
    published_at = models.DateTimeField(null=True, blank=True)
    archived_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ("-priority", "-published_at", "-created_at")
        indexes = [
            models.Index(
                fields=("status", "publication_start", "expires_at"),
                name="announce_live_window_idx",
            ),
        ]

    def clean(self):
        super().clean()
        errors = {}
        geo_targets = (
            self.target_diocese_id,
            self.target_deanery_id,
            self.target_parish_id,
            self.target_account_unit_id,
        )
        has_any_geo_target = any(geo_targets)

        if self.expires_at and self.expires_at <= self.publication_start:
            errors["expires_at"] = "Expiry must be later than the publication start."

        if self.audience == self.Audience.EVERYONE:
            if has_any_geo_target or self.target_role or self.target_office_id:
                errors["audience"] = "Everyone announcements cannot have a target."
        elif self.audience in {
            self.Audience.DIOCESE,
            self.Audience.DEANERY,
            self.Audience.PARISH,
        }:
            if self.target_role or self.target_office_id or sum(bool(v) for v in geo_targets) != 1:
                errors["audience"] = "Select exactly one matching organizational target."
            else:
                try:
                    target_level, _ = self._scope_key()
                    if target_level != self.audience:
                        errors["audience"] = "The selected target does not match the audience level."
                except (AttributeError, ValueError):
                    errors["audience"] = "The selected organizational target is unavailable."
        elif self.audience == self.Audience.OFFICE_ROLE:
            if has_any_geo_target or bool(self.target_role) == bool(self.target_office_id):
                errors["audience"] = "Select exactly one office or supported role target."
        else:
            errors["audience"] = "Select a supported announcement audience."

        if errors:
            raise ValidationError(errors)

    def _scope_key(self):
        if self.target_diocese_id:
            d = self.target_diocese
            return self.Audience.DIOCESE, f"diocese={self._code(d.code, d.name)}"
        if self.target_deanery_id:
            d = self.target_deanery.diocese
            n = self.target_deanery
            return self.Audience.DEANERY, (
                f"diocese={self._code(d.code, d.name)}/"
                f"deanery={self._code(n.code, n.name)}"
            )
        if self.target_parish_id:
            p = self.target_parish
            n = p.deanery
            d = n.diocese
            return self.Audience.PARISH, (
                f"diocese={self._code(d.code, d.name)}/"
                f"deanery={self._code(n.code, n.name)}/"
                f"parish={self._code(p.code, p.name)}"
            )
        unit = self.target_account_unit
        chain = [unit]
        while chain[-1].parent_id:
            chain.append(chain[-1].parent)
        chain.reverse()
        level_names = {
            "diocese": self.Audience.DIOCESE,
            "deanery": self.Audience.DEANERY,
            "parish": self.Audience.PARISH,
        }
        if unit.unit_type not in level_names:
            raise ValueError("Unsupported organizational unit type.")
        return level_names[unit.unit_type], "/".join(
            f"{part.unit_type}={self._code(part.code, part.name)}"
            for part in chain
        )

    @staticmethod
    def _code(code, name):
        return (code or slugify(name)).strip().casefold()

    @property
    def is_currently_published(self):
        now = timezone.now()
        return (
            self.status == self.Status.PUBLISHED
            and self.publication_start <= now
            and (self.expires_at is None or self.expires_at > now)
        )

    def publish(self, *, actor, now=None):
        now = now or timezone.now()
        self.full_clean()
        self.status = self.Status.PUBLISHED
        self.published_by = actor
        self.published_at = now
        self.archived_at = None
        self.save()

    def unpublish(self):
        self.status = self.Status.DRAFT
        self.save(update_fields=("status", "updated_at"))

    def archive(self, *, now=None):
        self.status = self.Status.ARCHIVED
        self.archived_at = now or timezone.now()
        self.save(update_fields=("status", "archived_at", "updated_at"))

    def __str__(self):
        return self.title
