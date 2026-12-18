"""Remove resume files from disk when their row is deleted (a deleted job cascades to its
applications). Personal data shouldn't linger as orphaned files."""
from django.db import transaction
from django.db.models.signals import post_delete, pre_save
from django.dispatch import receiver

from .models import Application, CandidateProfile


def _delete_file(field_file):
    if field_file and field_file.name:
        storage, name = field_file.storage, field_file.name
        # only after the transaction commits: a rolled-back delete must not lose the file
        transaction.on_commit(lambda: storage.delete(name))


@receiver(post_delete, sender=Application)
@receiver(post_delete, sender=CandidateProfile)
def delete_resume_file(sender, instance, **kwargs):
    _delete_file(instance.resume)


@receiver(pre_save, sender=CandidateProfile)
def delete_replaced_profile_resume(sender, instance, **kwargs):
    """When a candidate uploads a new default resume, remove the old one.
    (Application resumes are separate copies, so past applications keep theirs.)"""
    if not instance.pk:
        return
    old = CandidateProfile.objects.filter(pk=instance.pk).values_list("resume", flat=True).first()
    if old and old != instance.resume.name:
        storage = instance.resume.storage
        transaction.on_commit(lambda: storage.delete(old))
