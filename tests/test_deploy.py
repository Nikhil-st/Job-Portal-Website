# ruff: noqa: F811 - pytest fixtures imported from test_jobs are re-bound as test arguments
"""Deployment-mode behaviour: database-backed resumes, health probe, idempotent seeding."""
import pytest
from django.core.management import call_command
from django.test import Client

from accounts.models import User
from jobs.models import Application, Job, ResumeFile
from tests.test_jobs import (  # noqa: F401 - shared fixtures
    _private,
    apply_data,
    cand_client,
    candidate,
    job,
    pdf,
    staff_client,
)


@pytest.fixture
def db_storage(settings):
    settings.RESUME_STORAGE = "database"


def test_resume_in_database_upload_download_and_delete(
        db_storage, cand_client, staff_client, job, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        r = cand_client.post(f"/jobs/{job.slug}/apply/", {**apply_data(), "resume_file": pdf()})
    assert r.status_code == 302
    app = Application.objects.get()
    # application copy + profile copy, both in the database, nothing on disk
    assert ResumeFile.objects.count() == 2
    blob = ResumeFile.objects.get(name=app.resume.name)
    assert bytes(blob.content).startswith(b"%PDF-") and blob.size == len(bytes(blob.content))
    with pytest.raises(NotImplementedError):
        _ = app.resume.path

    resp = staff_client.get(f"/resumes/{app.pk}/")
    assert resp.status_code == 200 and b"".join(resp.streaming_content).startswith(b"%PDF-")
    assert Client().get(f"/resumes/{app.pk}/").status_code == 302

    # deleting the job removes the application's resume bytes too
    with django_capture_on_commit_callbacks(execute=True):
        job.delete()
    assert not ResumeFile.objects.filter(name=app.resume.name).exists()


def test_reapply_reuses_saved_resume_from_database(db_storage, cand_client, job, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        cand_client.post(f"/jobs/{job.slug}/apply/", {**apply_data(), "resume_file": pdf()})
    other = Job.objects.create(**{f.name: getattr(job, f.name) for f in Job._meta.fields
                                  if f.name not in ("id", "slug", "title")}, title="Backend Engineer")
    with django_capture_on_commit_callbacks(execute=True):
        r = cand_client.post(f"/jobs/{other.slug}/apply/", apply_data(resume_choice="saved"))
    assert r.status_code == 302
    assert Application.objects.count() == 2 and ResumeFile.objects.count() == 3


def test_healthz_bypasses_host_check_and_https_redirect(db, settings):
    settings.ALLOWED_HOSTS = ["jobportal.onrender.com"]
    settings.SECURE_SSL_REDIRECT = True
    r = Client(HTTP_HOST="10.0.0.5:10000").get("/healthz")
    assert r.status_code == 200 and r.json() == {"status": "ok"}


def test_seed_if_empty_is_idempotent_and_uses_env_password(db, monkeypatch):
    monkeypatch.setenv("DEMO_ADMIN_PASSWORD", "Live-Only-Secret-9431")
    call_command("seed_demo", "--if-empty")
    jobs = Job.objects.count()
    admin = User.objects.get(username="admin")
    assert jobs > 0 and admin.check_password("Live-Only-Secret-9431")
    assert not admin.check_password("Admin@JobPortal26")
    Job.objects.filter(title="Python Full Stack Developer").update(openings=9)
    call_command("seed_demo", "--if-empty")  # second deploy: must not overwrite admin edits
    assert Job.objects.count() == jobs
    assert Job.objects.get(title="Python Full Stack Developer").openings == 9
