"""Resume upload checks.

The extension and the browser's content type are both easy to fake, so we
also check the file's first bytes (its "magic number") and, for .docx, that
it really is a Word document inside.
"""
import re
import uuid
import zipfile
from pathlib import Path

from django.core.exceptions import ValidationError
from django.utils.deconstruct import deconstructible

MAX_RESUME_BYTES = 5 * 1024 * 1024
ALLOWED = {".pdf": "PDF", ".docx": "Word (.docx)", ".doc": "Word (.doc)"}
OLE_MAGIC = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"  # legacy .doc


def validate_resume(f):
    name = getattr(f, "name", "") or ""
    ext = Path(name).suffix.lower()
    if ext not in ALLOWED:
        raise ValidationError("Upload your resume as a PDF or Word file (.pdf, .docx or .doc).")
    if f.size == 0:
        raise ValidationError("This file is empty.")
    if f.size > MAX_RESUME_BYTES:
        raise ValidationError(f"Your file is {f.size / 1024 / 1024:.1f} MB. The limit is 5 MB.")
    f.seek(0)
    head = f.read(8)
    f.seek(0)
    ok = (
        (ext == ".pdf" and head.startswith(b"%PDF-"))
        or (ext == ".doc" and head == OLE_MAGIC)
        or (ext == ".docx" and head.startswith(b"PK\x03\x04") and _is_docx(f))
    )
    f.seek(0)
    if not ok:
        raise ValidationError(f"This file doesn't look like a real {ALLOWED[ext]} document. Please export it again and retry.")


def _is_docx(f) -> bool:
    try:
        with zipfile.ZipFile(f) as z:
            return "word/document.xml" in z.namelist()
    except zipfile.BadZipFile:
        return False
    finally:
        f.seek(0)


def clean_display_name(name: str) -> str:
    """Keep the candidate's file name for display/download, minus anything unsafe for headers or paths."""
    base = Path(name or "resume").name
    stem, ext = Path(base).stem, Path(base).suffix.lower()
    stem = re.sub(r"[^\w\- ]+", "", stem, flags=re.UNICODE).strip()[:80] or "resume"
    return f"{stem}{ext}"


@deconstructible
class ResumePath:
    """resumes/2026/12/<random>.pdf — no candidate data in paths, no clashes."""

    def __call__(self, instance, filename):
        from django.utils import timezone

        now = timezone.now()
        return f"resumes/{now:%Y/%m}/{uuid.uuid4().hex}{Path(filename).suffix.lower()[:5]}"
