from unittest import TestCase
from unittest.mock import patch

import django
from django.core.exceptions import ValidationError

django.setup()

from apps.members.forms.registration_form import (  # noqa: E402
    MembershipRegistrationForm,
)
from apps.members.models import Rank  # noqa: E402
from apps.organizations.models import Deanery, Parish, Station  # noqa: E402


REQUIRED_PROFILE_FIELDS = (
    "sex",
    "email",
    "state_of_origin",
    "local_government_area",
    "village_town",
    "residential_address",
    "occupation",
)


class RegistrationRequiredFieldTests(TestCase):
    def form(self, data=None):
        # Form construction normally reads option lists from organization and
        # rank querysets. Keep this field-validation test database independent.
        with (
            patch.object(Rank.objects, "values_list", return_value=[]),
            patch.object(
                Deanery.objects,
                "filter",
                return_value=Deanery.objects.none(),
            ),
            patch.object(
                Parish.objects,
                "filter",
                return_value=Parish.objects.none(),
            ),
            patch.object(
                Station.objects,
                "filter",
                return_value=Station.objects.none(),
            ),
        ):
            return MembershipRegistrationForm(data=data)

    def test_required_fields_reject_empty_and_whitespace_values(self):
        values = {
            "sex": "",
            "email": "   ",
            "state_of_origin": "",
            "local_government_area": "",
            "village_town": "  ",
            "residential_address": " \n ",
            "occupation": "\t",
        }
        form = self.form()

        for field_name in REQUIRED_PROFILE_FIELDS:
            with self.subTest(field=field_name):
                self.assertTrue(form.fields[field_name].required)
                with self.assertRaises(ValidationError):
                    form.fields[field_name].clean(values[field_name])

    def test_email_uses_email_address_validation(self):
        form = self.form()
        with self.assertRaises(ValidationError):
            form.fields["email"].clean("invalid-address")
        self.assertEqual(
            form.fields["email"].clean("person@example.org"),
            "person@example.org",
        )

    def test_lga_choices_are_limited_to_the_selected_state(self):
        form = self.form(data={"state_of_origin": "Enugu"})
        self.assertEqual(
            form.fields["local_government_area"].clean("Nsukka"),
            "Nsukka",
        )
        with self.assertRaisesRegex(
            ValidationError,
            "Choose a local government area that belongs to the selected state.",
        ):
            form.fields["local_government_area"].clean("Aba North")
