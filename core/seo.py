"""Page meta tags and safe JSON-LD rendering."""
from __future__ import annotations

import json

from django.conf import settings
from django.utils.html import escape
from django.utils.safestring import mark_safe


def meta(title: str, description: str, path: str) -> dict:
    return {"title": escape(title), "description": escape(description), "canonical": settings.SITE_URL.rstrip("/") + path}


def render_jsonld(*blocks) -> str:
    """Serialise safely: a "</script>" inside job text can't break out of the tag."""
    out = []
    for b in blocks:
        if b:
            payload = json.dumps(b, ensure_ascii=False).replace("</", "<\\/")
            out.append(f'<script type="application/ld+json">{payload}</script>')
    return mark_safe("\n".join(out))  # noqa: S308 - JSON-encoded and "</" escaped above
