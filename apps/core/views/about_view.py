"""Public M.O.D. Nsukka Diocese About page."""

from django.shortcuts import render
from django.views import View

from apps.chairman.selectors.diocesan_events import (
    upcoming_public_events,
)
from apps.chairman.services.public_event_photographs import public_event_photographs
from apps.core.services.institutional_branding import INSTITUTIONAL_BRANDING


ABOUT_SECTIONS = (
    {
        "key": "about",
        "title": "About M.O.D.",
        "summary": "Our movement, identity and place in the Diocese.",
        "icon": "✥",
    },
    {
        "key": "identity",
        "title": "Our Identity",
        "summary": "What M.O.D. means and its Catholic foundation.",
        "icon": "♧",
    },
    {
        "key": "founder",
        "title": "Our Founder",
        "summary": "The inspiration behind the Movement.",
        "icon": "✦",
    },
    {
        "key": "history",
        "title": "Our History",
        "summary": "The journey of M.O.D. in Nigeria.",
        "icon": "◷",
    },
    {
        "key": "diocese-history",
        "title": "Nsukka Diocese History",
        "summary": "Our beginnings and milestones.",
        "icon": "⌂",
    },
    {
        "key": "vision",
        "title": "Our Vision",
        "summary": "The future the movement seeks to build.",
        "icon": "◎",
    },
    {
        "key": "mission",
        "title": "Our Mission",
        "summary": "The work and service the movement proposes.",
        "icon": "➤",
    },
    {
        "key": "objectives",
        "title": "Our Objectives",
        "summary": "Purposes proposed to guide our work.",
        "icon": "☷",
    },
    {
        "key": "values",
        "title": "Our Core Values",
        "summary": "Faith, Discipline and Service.",
        "icon": "★",
    },
    {
        "key": "structure",
        "title": "Organizational Structure",
        "summary": "Diocese → Deanery → Parish.",
        "icon": "▥",
    },
    {
        "key": "leadership",
        "title": "Our Leadership",
        "summary": "Leadership through responsibility and service.",
        "icon": "♙",
    },
    {
        "key": "chaplaincy",
        "title": "Our Chaplaincy",
        "summary": "Spiritual guidance and Catholic formation.",
        "icon": "✝",
    },
    {
        "key": "activities",
        "title": "Activities and Programmes",
        "summary": "Public events and activities.",
        "icon": "▦",
    },
    {
        "key": "gallery",
        "title": "Gallery & Historical Archives",
        "summary": "Approved public event photographs.",
        "icon": "▧",
    },
    {
        "key": "membership",
        "title": "Membership Information",
        "summary": "Join the Movement.",
        "icon": "◉",
    },
    {
        "key": "publications",
        "title": "Publications & References",
        "summary": "Sources for our history and institutional information.",
        "icon": "▤",
    },
    {
        "key": "join",
        "title": "Become Part of the Movement",
        "summary": "Faith. Discipline. Service.",
        "icon": "→",
    },
    {
        "key": "contact",
        "title": "Official Contact",
        "summary": "Confirmed diocesan contact and information.",
        "icon": "⌖",
    },
    {
        "key": "references",
        "title": "References & Further Reading",
        "summary": "Evidence supporting statements on this page.",
        "icon": "↗",
    },
)


class AboutView(View):
    template_name = "about.html"

    def get(self, request):
        gallery_images = public_event_photographs(limit=8)

        return render(
            request,
            self.template_name,
            {
                "about_sections": ABOUT_SECTIONS,
                "about_references": {},
                "about_gallery_images": gallery_images,
                "about_upcoming_events": list(upcoming_public_events()[:4]),
                "public_contact": {
                    "command": INSTITUTIONAL_BRANDING["command"],
                    "email": INSTITUTIONAL_BRANDING["email"],
                    "telegram": INSTITUTIONAL_BRANDING["telegram"],
                    "telegram_url": INSTITUTIONAL_BRANDING["telegram_url"],
                    "headquarters": INSTITUTIONAL_BRANDING["headquarters"],
                },
            },
        )
