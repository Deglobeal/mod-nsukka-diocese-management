from django import template

from apps.announcements.selectors import get_visible_announcements


register = template.Library()


@register.inclusion_tag(
    "announcements/_ticker.html",
    takes_context=True,
)
def dashboard_announcement_ticker(context):
    request = context.get("request")
    announcements = list(get_visible_announcements(request))
    if not announcements:
        return {"announcements": ()}
    text_length = sum(
        len(item.title) + len(item.message) + 4
        for item in announcements
    )
    duration = min(180, max(24, int(text_length * 0.16)))
    return {
        "announcements": announcements,
        "announcement_scroll_duration": duration,
    }
