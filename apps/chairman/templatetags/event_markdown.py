import html
import re

from django import template
from django.utils.safestring import mark_safe


register = template.Library()

_HEADING = re.compile(r"^\s{0,3}\\?(#{1,3})\s+(.+?)\s*#*\s*$")
_LIST_ITEM = re.compile(r"^\s*(?:(- |\* |\+ )|(\d+\. ))(.+)$")
_BOLD = re.compile(r"\*\*(.+?)\*\*")
_ITALIC = re.compile(r"(?<!\*)\*([^*\n]+?)\*(?!\*)")
_ESCAPED_MARKDOWN = re.compile(r"\\([\\`*_{}\[\]()#+.!>-])")


def _unescape_markdown(text):
    return _ESCAPED_MARKDOWN.sub(r"\1", text)


def _inline(text):
    safe_text = html.escape(_unescape_markdown(text), quote=True)
    safe_text = _BOLD.sub(r"<strong>\1</strong>", safe_text)
    return _ITALIC.sub(r"<em>\1</em>", safe_text)


@register.filter
def event_markdown(value):
    """Render the event description Markdown subset without accepting raw HTML."""
    if not value:
        return ""

    output = []
    paragraph = []
    list_type = None

    def close_paragraph():
        if paragraph:
            content = "<br>".join(_inline(line) for line in paragraph)
            output.append(f"<p>{content}</p>")
            paragraph.clear()

    def close_list():
        nonlocal list_type
        if list_type:
            output.append(f"</{list_type}>")
            list_type = None

    for raw_line in str(value).replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        line = _unescape_markdown(raw_line).strip()
        if not line:
            close_paragraph()
            close_list()
            continue

        heading = _HEADING.match(line)
        if heading:
            close_paragraph()
            close_list()
            level = len(heading.group(1))
            output.append(f"<h{level}>{_inline(heading.group(2))}</h{level}>")
            continue

        item = _LIST_ITEM.match(line)
        if item:
            close_paragraph()
            item_type = "ol" if item.group(2) else "ul"
            if list_type != item_type:
                close_list()
                list_type = item_type
                output.append(f"<{list_type}>")
            output.append(f"<li>{_inline(item.group(3))}</li>")
            continue

        close_list()
        paragraph.append(line)

    close_paragraph()
    close_list()
    return mark_safe("\n".join(output))
