"""Private file storage for resumes.

Resumes hold personal data, so they never live under MEDIA_ROOT (which Nginx
serves publicly) and have no URL at all: `.url()` raises. The only way to read
one is the permission-checked download view.

Two backends, picked with the RESUME_STORAGE setting:

* "filesystem" (default): files under PRIVATE_MEDIA_ROOT. Use this on a server
  or container with a persistent disk/volume.
* "database": file bytes are kept in the ResumeFile table. Use this on hosts
  whose local disk is wiped on every deploy or restart (e.g. free PaaS tiers),
  so resumes survive as long as the database does.
"""
import os

from django.conf import settings
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.utils.deconstruct import deconstructible


def _use_database():
    return getattr(settings, "RESUME_STORAGE", "filesystem") == "database"


def _blob_model():
    from .models import ResumeFile  # imported lazily: models import this module

    return ResumeFile


@deconstructible
class PrivateStorage(FileSystemStorage):
    def __init__(self):
        super().__init__(base_url=None)

    # Read the setting on every access (not cached) so tests and deployments can point it elsewhere.
    @property
    def base_location(self):
        return str(settings.PRIVATE_MEDIA_ROOT)

    @property
    def location(self):
        return os.path.abspath(self.base_location)

    def url(self, name):
        raise ValueError("Private files have no public URL; use the download view.")

    # --- database backend -------------------------------------------------
    def _open(self, name, mode="rb"):
        if not _use_database():
            return super()._open(name, mode)
        try:
            blob = _blob_model().objects.get(name=name)
        except _blob_model().DoesNotExist:
            raise FileNotFoundError(name) from None
        f = ContentFile(bytes(blob.content), name=name)
        return f

    def _save(self, name, content):
        if not _use_database():
            return super()._save(name, content)
        if hasattr(content, "seek"):
            content.seek(0)
        data = b"".join(content.chunks()) if hasattr(content, "chunks") else content.read()
        _blob_model().objects.create(name=name, content=data, size=len(data))
        return name

    def delete(self, name):
        if not _use_database():
            return super().delete(name)
        if name:
            _blob_model().objects.filter(name=name).delete()

    def exists(self, name):
        if not _use_database():
            return super().exists(name)
        return _blob_model().objects.filter(name=name).exists()

    def size(self, name):
        if not _use_database():
            return super().size(name)
        blob = _blob_model().objects.filter(name=name).only("size").first()
        if blob is None:
            raise FileNotFoundError(name)
        return blob.size

    def path(self, name):
        if _use_database():
            raise NotImplementedError("Resumes are stored in the database; there is no local path.")
        return super().path(name)


private_storage = PrivateStorage()
