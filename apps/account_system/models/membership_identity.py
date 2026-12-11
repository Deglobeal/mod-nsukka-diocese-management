from django.db import models


class MembershipIdentity(models.Model):
    """Permanent membership identifiers owned by the Account System."""

    person = models.OneToOneField(
        "account_system.PersonIdentity",
        on_delete=models.PROTECT,
        related_name="membership_identity",
    )
    official_membership_id = models.CharField(
        max_length=80,
        unique=True,
    )
    uniform_id = models.CharField(
        max_length=8,
        unique=True,
    )
    allocated_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Membership identity"
        verbose_name_plural = "Membership identities"

    def __str__(self):
        return self.official_membership_id
