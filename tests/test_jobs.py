"""Job portal: the 6 requirements, plus privacy, security and edge cases."""
import csv
import io
import json
import re
import zipfile
from datetime import timedelta
from decimal import Decimal

import pytest
from django.core import mail
from django.core.cache import cache
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client
from django.utils import timezone

from accounts.models import User
from jobs.models import Application, ApplicationEvent, CandidateProfile, Job
from jobs.seed import make_pdf
from jobs.services import ApplicationError, apply_to_job, change_status, register_candidate

TODAY = timezone.localdate


@pytest.fixture(autouse=True)
def _private(settings, tmp_path):
    settings.PRIVATE_MEDIA_ROOT = tmp_path / "private"
    settings.MEDIA_ROOT = tmp_path / "public"
    cache.clear()


def pdf(name="My Resume.pdf", lines=("Asha Rao", "Python developer")):
    return SimpleUploadedFile(name, make_pdf(list(lines)), content_type="application/pdf")


def docx(name="cv.docx"):
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("[Content_Types].xml", "<Types/>")
        z.writestr("word/document.xml", "<w:document/>")
    return SimpleUploadedFile(name, buf.getvalue(), content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document")


def make_job(**kw):
    defaults = dict(title="Python Full Stack Developer", company="Nimbus Softworks", location="Bengaluru", category="it",
                    experience_min=2, experience_max=5,
                    salary_min=Decimal("6"), salary_max=Decimal("12"), summary="Build our platform.",
                    description="- Build APIs\n- Review code", requirements="- Django\n- React",
                    skills=["Python", "Django"], status="published", deadline=TODAY() + timedelta(days=20))
    defaults.update(kw)
    return Job.objects.create(**defaults)


@pytest.fixture
def job(db):
    return make_job()


@pytest.fixture
def candidate(db):
    return register_candidate(full_name="Asha Rao", email="Asha@Example.com", password="Str0ng-pass-2026", phone="+91 98765 43210")


@pytest.fixture
def cand_client(candidate):
    c = Client()
    c.force_login(candidate)
    return c


@pytest.fixture
def staff_client(db):
    u = User.objects.create_user("hr", password="x" * 12, role="admin", is_staff=True, first_name="Meera")
    c = Client()
    c.force_login(u)
    return c


def apply_data(**over):
    d = {"phone": "+91 98765 43210", "city": "Noida", "experience_years": "3", "notice_period_days": "30",
         "expected_salary": "9", "linkedin_url": "", "cover_letter": "Keen to join.", "consent": "on",
         "resume_choice": "new", "save_to_profile": "on"}
    d.update(over)
    return d


# 1. Candidate registration & login ----------------------------------------------------
def test_register_creates_candidate_and_signs_in(client, db):
    r = client.post("/register/", {"full_name": "Rohit Verma", "email": "Rohit@Example.com", "phone": "",
                                           "password1": "Find-jobs-2026", "password2": "Find-jobs-2026", "agree": "on"})
    assert r.status_code == 302
    u = User.objects.get(email="rohit@example.com")
    assert u.username == "rohit@example.com" and u.role == "candidate" and not u.is_staff
    assert u.first_name == "Rohit" and u.last_name == "Verma" and u.check_password("Find-jobs-2026")
    assert CandidateProfile.objects.filter(user=u).exists()
    assert client.get("/my-applications/").status_code == 200  # signed in


def test_register_redirects_back_to_the_job(client, job):
    nxt = f"/jobs/{job.slug}/apply/"
    r = client.post(f"/register/?next={nxt}", {"full_name": "Rohit Verma", "email": "r@example.com", "next": nxt,
                                                       "password1": "Find-jobs-2026", "password2": "Find-jobs-2026", "agree": "on"})
    assert r["Location"] == nxt


@pytest.mark.parametrize("over,field,msg", [
    ({"email": "ASHA@example.com"}, "email", "already exists"),
    ({"password1": "password123", "password2": "password123"}, "password1", "too common"),
    ({"password2": "Different-2026x"}, "password2", "don't match"),
    ({"full_name": "R2-D2"}, "full_name", "letters only"),
    ({"agree": ""}, "agree", "accept this"),
    ({"phone": "12ab"}, "phone", "valid phone"),
])
def test_register_validation(client, candidate, over, field, msg):
    data = {"full_name": "Rohit Verma", "email": "rohit@example.com", "password1": "Find-jobs-2026",
            "password2": "Find-jobs-2026", "agree": "on", **over}
    r = client.post("/register/", data)
    assert r.status_code == 200
    assert msg in " ".join(r.context["form"].errors[field])


def test_login_with_email_any_case_and_logout(client, candidate):
    r = client.post("/login/", {"username": "ASHA@example.com", "password": "Str0ng-pass-2026"})
    assert r.status_code == 302 and r["Location"] == "/"
    assert client.get("/profile/").status_code == 200
    assert client.get("/logout/").status_code == 405  # logging out needs POST (no CSRF logout links)
    client.post("/logout/")
    assert client.get("/profile/").status_code == 302


def test_wrong_password_friendly_message(client, candidate):
    r = client.post("/login/", {"username": "asha@example.com", "password": "nope"})
    assert "don&#x27;t match" in r.content.decode()


def test_login_open_redirect_blocked(client, candidate):
    r = client.post("/login/?next=https://evil.example/", {"username": "asha@example.com", "password": "Str0ng-pass-2026",
                                                                    "next": "https://evil.example/"})
    assert r["Location"] == "/"


def test_login_rate_limited(client, candidate):
    for _ in range(10):
        client.post("/login/", {"username": "asha@example.com", "password": "wrong"})
    r = client.post("/login/", {"username": "asha@example.com", "password": "Str0ng-pass-2026"})
    assert r.status_code == 200 and "Too many sign-in attempts" in r.content.decode()


def test_password_reset_email(client, candidate):
    mail.outbox.clear()
    client.post("/password-reset/", {"email": "asha@example.com"})
    assert len(mail.outbox) == 1
    body = mail.outbox[0].body
    assert mail.outbox[0].subject == "Reset your JobPortal password"
    link = re.search(r"http://testserver(/password-reset/\S+/)", body).group(1)
    r = client.get(link, follow=True)
    client.post(r.redirect_chain[-1][0], {"new_password1": "Brand-new-pass-26", "new_password2": "Brand-new-pass-26"})
    candidate.refresh_from_db()
    assert candidate.check_password("Brand-new-pass-26")


def test_password_reset_does_not_reveal_unknown_emails(client, db):
    r = client.post("/password-reset/", {"email": "nobody@example.com"})
    assert r["Location"] == "/password-reset/sent/" and mail.outbox == []


# 2. Display job openings ---------------------------------------------------------------
def test_only_open_jobs_listed(client, db):
    make_job(title="Open Role")
    make_job(title="Draft Role", status="draft")
    make_job(title="Closed Role", status="closed")
    make_job(title="Expired Role", deadline=TODAY() - timedelta(days=1))
    make_job(title="Closes Today Role", deadline=TODAY())
    html = client.get("/").content.decode()
    assert "Open Role" in html and "Closes Today Role" in html
    assert "Draft Role" not in html and "Closed Role" not in html and "Expired Role" not in html


@pytest.mark.parametrize("lo,hi,label", [("6", "12", "₹6–12 LPA"), ("3.5", "6", "₹3.5–6 LPA"), ("10", "15", "₹10–15 LPA")])
def test_salary_label_reads_naturally_after_db_roundtrip(db, lo, hi, label):
    j = Job.objects.get(pk=make_job(salary_min=Decimal(lo), salary_max=Decimal(hi)).pk)
    assert j.salary_label == label


def test_job_card_shows_key_facts(client, job):
    html = client.get("/").content.decode()
    assert "2–5 yrs" in html and "₹6–12 LPA" in html and "Python" in html


def test_job_detail_with_google_jobs_schema(client, job):
    html = client.get(job.get_absolute_url()).content.decode()
    data = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S).group(1))
    assert data["@type"] == "JobPosting" and data["title"] == job.title
    assert data["baseSalary"]["value"]["minValue"] == 600000 and data["validThrough"].startswith(str(job.deadline))
    assert "<li>Build APIs</li>" in html  # "- " lines rendered as bullets


def test_job_text_is_escaped(client, db):
    j = make_job(description="- <script>alert(1)</script>\n<b>bold</b>")
    html = client.get(j.get_absolute_url()).content.decode()
    assert "<script>alert(1)</script>" not in html and "&lt;b&gt;bold&lt;/b&gt;" in html


def test_draft_hidden_from_public_but_previewable_by_staff(client, staff_client, db):
    j = make_job(status="draft")
    assert client.get(j.get_absolute_url()).status_code == 404
    assert "Draft preview" in staff_client.get(j.get_absolute_url()).content.decode()


def test_closed_job_page_says_closed_without_schema(client, db):
    j = make_job(status="closed")
    html = client.get(j.get_absolute_url()).content.decode()
    assert "no longer accepting" in html and "JobPosting" not in html


# 3. Search by designation ----------------------------------------------------------------
@pytest.fixture
def several(db):
    for t, dept, skills in [("Python Full Stack Developer", "it", ["Python"]), ("SEO Executive", "marketing", ["SEO"]),
                            ("Senior Python Developer", "it", ["Python"]), ("Inside Sales Executive", "sales", []),
                            ("Data Analyst", "it", ["Python", "SQL"])]:
        make_job(title=t, category=dept, skills=skills)


@pytest.mark.parametrize("q,first,expected", [
    # the exact phrase in a title ranks first; titles with both words follow
    ("python developer", "Senior Python Developer", {"Python Full Stack Developer", "Senior Python Developer"}),
    ("SEO", "SEO Executive", {"SEO Executive"}),
    ("seo executive", "SEO Executive", {"SEO Executive"}),
    ("  inside   sales ", "Inside Sales Executive", {"Inside Sales Executive"}),
])
def test_search_by_designation(client, several, q, first, expected):
    titles = [j.title for j in client.get("/", {"q": q}).context["page"]]
    assert titles[0] == first and set(titles) == expected


def test_search_by_company_name(client, several):
    make_job(title="Accounts Executive", company="Greenleaf Healthcare", category="finance")
    titles = [j.title for j in client.get("/", {"q": "greenleaf"}).context["page"]]
    assert titles == ["Accounts Executive"]


def test_job_shows_company_everywhere(client, job):
    assert "Nimbus Softworks" in client.get("/").content.decode()
    html = client.get(job.get_absolute_url()).content.decode()
    assert "Nimbus Softworks" in html and '"hiringOrganization": {"@type": "Organization", "name": "Nimbus Softworks"}' in html


@pytest.mark.parametrize("over,field", [({"company": " "}, "company"), ({"location": ""}, "location")])
def test_job_form_requires_company_and_location(staff_client, over, field):
    r = staff_client.post("/manage/jobs/new/", job_form(**over))
    assert r.status_code == 200 and field in r.context["form"].errors


def test_title_match_ranks_above_skill_match(client, several):
    titles = [j.title for j in client.get("/", {"q": "python"}).context["page"]]
    assert titles[-1] == "Data Analyst"  # matches only through its skills


def test_filters_combine(client, several):
    make_job(title="Remote Python Developer", work_mode="remote", experience_min=0, experience_max=1)
    page = client.get("/", {"q": "python", "work_mode": "remote"}).context["page"]
    assert [j.title for j in page] == ["Remote Python Developer"]
    fresher = client.get("/", {"experience": "0"}).context["page"]
    assert [j.title for j in fresher] == ["Remote Python Developer"]


def test_search_bad_input_is_safe(client, several):
    r = client.get("/", {"q": "x" * 500, "experience": "abc", "category": "nonsense", "page": "999"})
    assert r.status_code == 200


def test_no_results_message(client, several):
    assert "No open jobs match" in client.get("/", {"q": "astronaut"}).content.decode()


def test_jobs_suggest_api(client, several):
    rows = client.get("/api/v1/jobs/", {"q": "seo"}).json()["results"]
    assert rows[0]["label"] == "SEO Executive" and rows[0]["url"].startswith("/jobs/")


# 4. Apply with resume upload --------------------------------------------------------------
def test_apply_requires_login(client, job):
    r = client.get(f"/jobs/{job.slug}/apply/")
    assert r.status_code == 302 and r["Location"].startswith("/login/?next=")


def test_staff_and_customers_cannot_apply(staff_client, job):
    r = staff_client.get(f"/jobs/{job.slug}/apply/")
    assert r.status_code == 302 and r["Location"] == "/"


def test_apply_with_pdf(cand_client, job, candidate, settings, django_capture_on_commit_callbacks):
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        r = cand_client.post(f"/jobs/{job.slug}/apply/", {**apply_data(), "resume_file": pdf()})
    app = Application.objects.get()
    assert r.status_code == 302 and r["Location"] == f"/applications/{app.reference}/submitted/"
    assert app.candidate == candidate and app.full_name == "Asha Rao" and app.email == "asha@example.com"
    assert app.resume_name == "My Resume.pdf" and app.experience_years == Decimal("3")
    # stored privately, under a random name, outside the public media folder
    path = app.resume.path
    assert path.startswith(str(settings.PRIVATE_MEDIA_ROOT)) and "My Resume" not in path
    with pytest.raises(ValueError):
        _ = app.resume.url
    # profile remembered for next time
    profile = CandidateProfile.objects.get(user=candidate)
    assert profile.city == "Noida" and profile.resume and profile.resume.name != app.resume.name
    # emails: candidate confirmation + HR alert
    subjects = [m.subject for m in mail.outbox]
    assert f"Application received: {job.title} at {job.company}" in subjects
    assert any(s.startswith("New application:") for s in subjects)
    assert app.events.get().actor_label == "Candidate"


def test_apply_with_docx_and_saved_resume(cand_client, candidate, db):
    j1, j2 = make_job(title="Role A"), make_job(title="Role B")
    cand_client.post(f"/jobs/{j1.slug}/apply/", {**apply_data(), "resume_file": docx()})
    r = cand_client.post(f"/jobs/{j2.slug}/apply/", {**apply_data(resume_choice="saved")})
    assert r.status_code == 302
    a1, a2 = Application.objects.get(job=j1), Application.objects.get(job=j2)
    assert a2.resume_name == "cv.docx" and a1.resume.name != a2.resume.name  # each application has its own copy


@pytest.mark.parametrize("upload,msg", [
    (lambda: SimpleUploadedFile("cv.pdf", b"MZ\x90\x00 this is an exe", content_type="application/pdf"), "doesn&#x27;t look like a real"),
    (lambda: SimpleUploadedFile("cv.exe", b"MZ", content_type="application/octet-stream"), "PDF or Word"),
    (lambda: SimpleUploadedFile("cv.docx", b"PK\x03\x04not-a-docx", content_type="application/zip"), "doesn&#x27;t look like a real"),
    (lambda: SimpleUploadedFile("cv.pdf", b"", content_type="application/pdf"), "empty"),
])
def test_bad_resumes_rejected(cand_client, job, upload, msg):
    r = cand_client.post(f"/jobs/{job.slug}/apply/", {**apply_data(), "resume_file": upload()})
    assert r.status_code == 200 and msg in r.content.decode() and not Application.objects.exists()


def test_oversized_resume_rejected(cand_client, job):
    big = SimpleUploadedFile("cv.pdf", b"%PDF-1.4" + b"0" * (5 * 1024 * 1024 + 10), content_type="application/pdf")
    r = cand_client.post(f"/jobs/{job.slug}/apply/", {**apply_data(), "resume_file": big})
    assert "The limit is 5 MB" in r.content.decode()


def test_resume_required(cand_client, job):
    r = cand_client.post(f"/jobs/{job.slug}/apply/", apply_data())
    assert "Please upload your resume" in r.content.decode()


@pytest.mark.parametrize("over,msg", [
    ({"phone": "abc"}, "valid phone"), ({"city": ""}, "This field is required"),
    ({"experience_years": "-1"}, "greater than or equal to 0"), ({"linkedin_url": "https://evil.example/x"}, "LinkedIn"),
    ({"consent": ""}, "confirm your details"),
])
def test_apply_validation(cand_client, job, over, msg):
    r = cand_client.post(f"/jobs/{job.slug}/apply/", {**apply_data(**over), "resume_file": pdf()})
    assert r.status_code == 200 and msg in r.content.decode()


def test_cannot_apply_twice(cand_client, job):
    cand_client.post(f"/jobs/{job.slug}/apply/", {**apply_data(), "resume_file": pdf()})
    r = cand_client.post(f"/jobs/{job.slug}/apply/", {**apply_data(), "resume_file": pdf()})
    assert r["Location"] == "/my-applications/" and Application.objects.count() == 1


def test_cannot_apply_to_closed_or_expired(candidate, db):
    for j in (make_job(title="C", status="closed"), make_job(title="E", deadline=TODAY() - timedelta(days=1))):
        with pytest.raises(ApplicationError, match="no longer accepting"):
            apply_to_job(j, candidate, {}, resume_file=pdf())


def test_resume_download_permissions(cand_client, candidate, staff_client, job, db):
    cand_client.post(f"/jobs/{job.slug}/apply/", {**apply_data(), "resume_file": pdf()})
    app = Application.objects.get()
    url = f"/resumes/{app.pk}/"
    r = cand_client.get(url)
    assert r.status_code == 200 and b"".join(r.streaming_content).startswith(b"%PDF")
    assert 'attachment; filename="My Resume.pdf"' in r["Content-Disposition"]
    assert r["X-Content-Type-Options"] == "nosniff" and "no-store" in r["Cache-Control"]
    assert staff_client.get(url).status_code == 200
    other = Client()
    other.force_login(register_candidate(full_name="Other Person", email="o@example.com", password="Str0ng-pass-2026"))
    assert other.get(url).status_code == 404  # another candidate can't read it
    assert Client().get(url).status_code == 302  # anonymous: sign in first


def test_withdraw(cand_client, job):
    cand_client.post(f"/jobs/{job.slug}/apply/", {**apply_data(), "resume_file": pdf()})
    app = Application.objects.get()
    cand_client.post(f"/applications/{app.reference}/withdraw/")
    app.refresh_from_db()
    assert app.status == "withdrawn" and app.events.first().actor_label == "Candidate"


def test_my_applications_lists_only_mine(cand_client, candidate, job):
    cand_client.post(f"/jobs/{job.slug}/apply/", {**apply_data(), "resume_file": pdf()})
    stranger = register_candidate(full_name="Other Person", email="o@example.com", password="Str0ng-pass-2026")
    apply_to_job(make_job(title="Secret Role"), stranger, {"phone": "1234567", "city": "X", "experience_years": 1}, resume_file=pdf())
    html = cand_client.get("/my-applications/").content.decode()
    assert job.title in html and "Secret Role" not in html


def test_profile_resume_replace_deletes_old_file(cand_client, candidate, django_capture_on_commit_callbacks):
    with django_capture_on_commit_callbacks(execute=True):
        cand_client.post("/profile/", {"full_name": "Asha Rao", "phone": "", "city": "Noida", "headline": "",
                                               "experience_years": "3", "linkedin_url": "", "new_resume": pdf("first.pdf")})
    profile = CandidateProfile.objects.get(user=candidate)
    old = profile.resume.path
    with django_capture_on_commit_callbacks(execute=True):
        cand_client.post("/profile/", {"full_name": "Asha Rao", "phone": "", "city": "Noida", "headline": "",
                                               "experience_years": "3", "linkedin_url": "", "new_resume": pdf("second.pdf")})
    profile.refresh_from_db()
    import os

    assert profile.resume_name == "second.pdf" and not os.path.exists(old)


# 5. Admin adds and deletes job openings -------------------------------------------------------
def job_form(**over):
    d = {"title": "SEO Executive", "company": "Cedar Learning", "category": "marketing", "location": "Noida", "work_mode": "onsite",
         "employment_type": "FULL_TIME", "shift": "day", "experience_min": "1", "experience_max": "3", "salary_min": "3.5",
         "salary_max": "6", "openings": "2", "deadline": str(TODAY() + timedelta(days=30)), "summary": "Grow organic traffic.",
         "description": "- Keyword research", "requirements": "- 1 year SEO", "benefits": "", "status": "published",
         "skills_text": "SEO, GA4, seo,  Search Console "}
    d.update(over)
    return d


def test_candidates_cannot_reach_admin_pages(cand_client, client, job):
    for url in ("/manage/", "/manage/jobs/new/", "/manage/applicants/", f"/manage/jobs/{job.pk}/delete/"):
        assert cand_client.get(url).status_code == 302
        assert client.get(url).status_code == 302


def test_admin_adds_job(staff_client, client):
    r = staff_client.post("/manage/jobs/new/", job_form())
    assert r.status_code == 302
    j = Job.objects.get(title="SEO Executive")
    assert j.status == "published" and j.published_at and j.slug == "seo-executive-cedar-learning-noida"
    assert j.skills == ["SEO", "GA4", "Search Console"]  # trimmed and de-duplicated
    assert "SEO Executive" in client.get("/").content.decode()


@pytest.mark.parametrize("over,field", [
    ({"experience_min": "5", "experience_max": "2"}, "experience_max"),
    ({"salary_min": "9", "salary_max": "4"}, "salary_max"),
    ({"deadline": str(TODAY() - timedelta(days=1))}, "deadline"),
    ({"title": "a"}, "title"),
    ({"summary": ""}, "summary"),
])
def test_job_form_validation(staff_client, over, field):
    r = staff_client.post("/manage/jobs/new/", job_form(**over))
    assert r.status_code == 200 and field in r.context["form"].errors


def test_admin_edits_closes_and_reopens(staff_client, client, job):
    staff_client.post(f"/manage/jobs/{job.pk}/edit/", job_form(title="Senior Python Developer", category="it"))
    job.refresh_from_db()
    assert job.title == "Senior Python Developer"
    staff_client.post(f"/manage/jobs/{job.pk}/status/", {"status": "closed"})
    assert job.title not in client.get("/").content.decode()
    staff_client.post(f"/manage/jobs/{job.pk}/status/", {"status": "published"})
    job.refresh_from_db()
    assert job.status == "published"


def test_admin_deletes_job_with_confirmation_and_files_removed(staff_client, candidate, job, django_capture_on_commit_callbacks):
    app = apply_to_job(job, candidate, {"phone": "1234567", "city": "Noida", "experience_years": 2}, resume_file=pdf())
    path = app.resume.path
    page = staff_client.get(f"/manage/jobs/{job.pk}/delete/").content.decode()
    assert "1 application" in page and "Close the job instead" in page
    with django_capture_on_commit_callbacks(execute=True):
        r = staff_client.post(f"/manage/jobs/{job.pk}/delete/")
    import os

    assert r.status_code == 302 and not Job.objects.filter(pk=job.pk).exists()
    assert not Application.objects.exists() and not os.path.exists(path)


def test_delete_requires_post(staff_client, job):
    staff_client.get(f"/manage/jobs/{job.pk}/delete/")
    assert Job.objects.filter(pk=job.pk).exists()


# 6. Admin views applicants -----------------------------------------------------------------
@pytest.fixture
def applied(candidate, job):
    return apply_to_job(job, candidate, {"phone": "+91 98765 43210", "city": "Noida", "experience_years": Decimal("3"),
                                         "notice_period_days": 30}, resume_file=pdf())


def test_admin_sees_applicants_and_filters(staff_client, applied, job):
    other = register_candidate(full_name="Rohit Verma", email="rohit@example.com", password="Str0ng-pass-2026")
    j2 = make_job(title="SEO Executive", category="marketing")
    apply_to_job(j2, other, {"phone": "1234567", "city": "Delhi", "experience_years": 1}, resume_file=pdf())
    html = staff_client.get("/manage/applicants/").content.decode()
    assert "Asha Rao" in html and "Rohit Verma" in html
    per_job = staff_client.get("/manage/applicants/", {"job": job.pk}).context["page"]
    assert [a.full_name for a in per_job] == ["Asha Rao"]
    assert [a.full_name for a in staff_client.get("/manage/applicants/", {"q": "delhi"}).context["page"]] == ["Rohit Verma"]
    assert [a.full_name for a in staff_client.get("/manage/applicants/", {"sort": "exp"}).context["page"]][0] == "Asha Rao"


def test_dashboard_counts(staff_client, applied):
    stats = staff_client.get("/manage/").context["stats"]
    assert stats["open"] == 1 and stats["applicants"] == 1 and stats["to_review"] == 1


def test_applicant_detail_and_status_flow(staff_client, applied, django_capture_on_commit_callbacks):
    page = staff_client.get(f"/manage/applicants/{applied.pk}/")
    assert "Asha Rao" in page.content.decode()
    assert {v for v, _ in page.context["status_form"].fields["status"].choices} == {"shortlisted", "interview", "rejected"}
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        staff_client.post(f"/manage/applicants/{applied.pk}/status/",
                          {"status": "interview", "note": "Monday 11:00, Noida office", "notify": "on"})
    applied.refresh_from_db()
    assert applied.status == "interview"
    msg = mail.outbox[-1]
    assert msg.subject == f"Interview invitation: {applied.job.title} at {applied.job.company}" and "Monday 11:00" in msg.body
    ev = applied.events.first()
    assert ev.actor_label == "Meera" and ev.candidate_notified


def test_invalid_pipeline_moves_blocked(applied):
    with pytest.raises(ApplicationError):
        change_status(applied, "hired")  # can't hire straight from "submitted"
    change_status(applied, "rejected", notify=False)
    with pytest.raises(ApplicationError):
        change_status(applied, "offered")


def test_rejection_email_is_courteous_and_optional(staff_client, applied, django_capture_on_commit_callbacks):
    mail.outbox.clear()
    with django_capture_on_commit_callbacks(execute=True):
        staff_client.post(f"/manage/applicants/{applied.pk}/status/", {"status": "rejected"})  # notify unticked
    assert mail.outbox == [] and not ApplicationEvent.objects.filter(to_status="rejected").first().candidate_notified


def test_staff_notes_hidden_from_candidate(staff_client, cand_client, applied):
    staff_client.post(f"/manage/applicants/{applied.pk}/notes/", {"staff_notes": "Strong Django, weak SQL"})
    assert "Strong Django" not in cand_client.get("/my-applications/").content.decode()
    assert "Strong Django" in staff_client.get(f"/manage/applicants/{applied.pk}/").content.decode()


def test_applicants_csv_export(staff_client, applied):
    r = staff_client.get("/manage/applicants/", {"export": "csv"})
    rows = list(csv.reader(io.StringIO(r.content.decode())))
    assert rows[0][1] == "Name" and rows[1][1] == "Asha Rao" and rows[1][3].startswith("'+91")  # formula-safe


def test_django_admin_lists_applications(applied, db):
    su = User.objects.create_superuser("root", "r@x.com", "x" * 12)
    c = Client()
    c.force_login(su)
    assert "Asha Rao" in c.get("/admin/jobs/application/").content.decode()


def test_resumes_never_under_public_media(settings, applied):
    import os

    public = str(settings.MEDIA_ROOT)
    assert not applied.resume.path.startswith(public)
    assert not os.path.exists(public) or not any(f.endswith(".pdf") for _, _, fs in os.walk(public) for f in fs)


def test_open_jobs_in_sitemap_private_pages_blocked(client, job, db):
    closed = make_job(title="Closed Role", status="closed")
    sm = client.get("/sitemap.xml").content.decode()
    assert job.get_absolute_url() in sm and closed.get_absolute_url() not in sm
    robots = client.get("/robots.txt").content.decode()
    assert "Disallow: /resumes/" in robots and "Disallow: /manage/" in robots


def test_logged_in_candidate_visiting_register_goes_to_dashboard(cand_client):
    assert cand_client.get("/register/")["Location"] == "/my-applications/"


def test_admin_signs_in_on_the_same_page_and_lands_on_dashboard(client, db):
    User.objects.create_user("hr2", "hr2@jobportal.example", "Hiring-team-2026", role="admin", is_staff=True)
    r = client.post("/login/", {"username": "HR2@jobportal.example", "password": "Hiring-team-2026"})
    assert r["Location"] == "/manage/"
    client.post("/logout/")
    assert client.post("/login/", {"username": "hr2", "password": "Hiring-team-2026"})["Location"] == "/manage/"


def test_admin_pages_send_visitors_to_our_login(client, db):
    r = client.get("/manage/applicants/")
    assert r["Location"] == "/login/?next=/manage/applicants/"


def test_signed_in_candidate_is_told_admin_pages_are_for_admins(cand_client):
    r = cand_client.get("/manage/", follow=True)
    assert r.redirect_chain[-1][0] == "/" and "for administrators" in r.content.decode()


def test_unknown_email_and_wrong_password_look_the_same(client, candidate):
    a = client.post("/login/", {"username": "nobody@example.com", "password": "Str0ng-pass-2026"}).content.decode()
    b = client.post("/login/", {"username": "asha@example.com", "password": "wrong-password-1"}).content.decode()
    assert "don&#x27;t match" in a and "don&#x27;t match" in b
