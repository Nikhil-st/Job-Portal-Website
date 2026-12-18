from django import template
from django.utils.html import escape, format_html_join
from django.utils.safestring import mark_safe

register = template.Library()


@register.filter
def bullets(text: str):
    """Plain text -> safe HTML. Lines starting with "- ", "* " or "• " become a bulleted list;
    other lines become paragraphs. Everything is escaped, so job text can never inject markup."""
    out, items = [], []

    def flush():
        if items:
            out.append("<ul>" + format_html_join("", "<li>{}</li>", ((i,) for i in items)) + "</ul>")
            items.clear()

    for raw in (text or "").splitlines():
        line = raw.strip()
        if line[:2] in ("- ", "* ") or line.startswith("• "):
            items.append(line[2:].strip())
        elif line:
            flush()
            out.append(f"<p>{escape(line)}</p>")
        else:
            flush()
    flush()
    return mark_safe("".join(out))  # noqa: S308 - every piece above is escaped


@register.filter
def posted_ago(dt):
    from django.utils import timezone

    if not dt:
        return ""
    days = (timezone.now() - dt).days
    if days <= 0:
        return "Posted today"
    if days == 1:
        return "Posted yesterday"
    if days < 30:
        return f"Posted {days} days ago"
    return f"Posted {dt:%d %b %Y}"
