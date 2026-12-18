"""Site-wide behaviour: security headers, error pages, health check, API docs, offline assets."""
import pytest
from django.contrib.auth import get_user_model


@pytest.fixture(autouse=True)
def _private(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / "private"


def test_security_headers(client, db):
    r = client.get("/")
    assert r["X-Frame-Options"] == "DENY" and r["X-Content-Type-Options"] == "nosniff"
    assert r["Referrer-Policy"] == "strict-origin-when-cross-origin" and "Permissions-Policy" in r


def test_custom_404(client, settings, db):
    settings.DEBUG = False
    r = client.get("/jobs/does-not-exist/")
    assert r.status_code == 404 and "find that page" in r.content.decode()


def test_healthz(client, db):
    assert client.get("/healthz").json() == {"status": "ok"}


def test_api_docs_and_schema(client, db):
    assert client.get("/api/v1/schema/").status_code == 200
    assert client.get("/api/v1/docs/").status_code == 200


def test_pages_work_offline(client, db):
    html = client.get("/").content.decode()
    assert "googleapis" not in html and "/static/fonts/fonts.css" in html


def test_custom_user_model_and_roles(db):
    User = get_user_model()
    assert User._meta.label == "accounts.User"
    assert User(role="candidate").is_candidate and not User(role="admin").is_candidate


def test_seed_command_creates_usable_demo(db, settings):
    from django.core.management import call_command

    from jobs.models import Application, Job

    call_command("seed_demo", verbosity=0)
    User = get_user_model()
    assert User.objects.get(username="admin").is_staff
    assert Job.objects.open().count() >= 8 and Application.objects.count() >= 5
    assert User.objects.get(username="aditi.sharma@example.com").check_password("Candidate@2026")
