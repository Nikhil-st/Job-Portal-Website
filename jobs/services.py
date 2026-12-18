from __future__ import annotations

import logging

from django.conf import settings
from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.mail import EmailMultiAlternatives
from django.db import IntegrityError, transaction
from django.db.models import Case, IntegerField, Q, Value, When
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone

from .models import Application, ApplicationEvent, CandidateProfile, Job
from .validators import clean_display_name

log = logging.getLogger(__name__)
User = get_user_model()
S = Application.Status

# Hiring pipeline: which status can follow which
ALLOWED_MOVES = {
    S.SUBMITTED: {S.SHORTLISTED, S.INTERVIEW, S.REJECTED},
    S.SHORTLISTED: {S.INTERVIEW, S.REJECTED},
    S.INTERVIEW: {S.OFFERED, S.REJECTED, S.SHORTLISTED},
    S.OFFERED: {S.HIRED, S.REJECTED},
    S.REJECTED: {S.SHORTLISTED},  # reconsider
    S.HIRED: set(),
    S.WITHDRAWN: set(),
}
# Candidates hear about these changes by email (staff can untick per change)
NOTIFY = {S.SHORTLISTED, S.INTERVIEW, S.OFFERED, S.REJECTED}


class ApplicationError(ValueError):
    """A rule stopped the action; the message is safe to show to the user."""


# --- Candidates ---------------------------------------------------------------------
@transaction.atomic
def register_candidate(*, full_name: str, email: str, password: str, phone: str = "") -> User:
    email = email.strip().lower()
    first, _, last = full_name.strip().partition(" ")
    user = User(username=email, email=email, first_name=first[:150], last_name=last.strip()[:150],
                role=User.Role.CANDIDATE)
    user.set_password(password)
    user.save()
    CandidateProfile.objects.create(user=user, phone=phone.strip())
    return user


def profile_for(user) -> CandidateProfile:
    profile, _ = CandidateProfile.objects.get_or_create(user=user)
    return profile


# --- Search ---------------------------------------------------------------------------
def search_jobs(q: str = "", *, category: str = "", location: str = "", work_mode: str = "",
                employment_type: str = "", experience: int | None = None, base=None):
    """Search by designation first. "python developer" matches titles containing both words;
    company names, skills and summaries count too, but rank below a title match."""
    qs = (base if base is not None else Job.objects.open())
    words = (q or "").split()[:8]
    for w in words:
        qs = qs.filter(Q(title__icontains=w) | Q(company__icontains=w) | Q(skills__icontains=w) | Q(summary__icontains=w)
                       | Q(category__icontains=w))
    if category:
        qs = qs.filter(category=category)
    if location:
        qs = qs.filter(location__icontains=location.strip()[:80])
    if work_mode:
        qs = qs.filter(work_mode=work_mode)
    if employment_type:
        qs = qs.filter(employment_type=employment_type)
    if experience is not None:
        qs = qs.filter(experience_min__lte=experience, experience_max__gte=experience)
    if words:
        phrase = " ".join(words)
        qs = qs.annotate(rank=Case(
            When(title__iexact=phrase, then=Value(0)),
            When(title__istartswith=phrase, then=Value(1)),
            When(title__icontains=phrase, then=Value(2)),
            When(title__icontains=words[0], then=Value(3)),
            default=Value(4), output_field=IntegerField()))
        return qs.order_by("rank", "-published_at")
    return qs.order_by("-published_at", "-created_at")


# --- Applying ---------------------------------------------------------------------------
def apply_to_job(job: Job, user, data: dict, resume_file=None, save_resume_to_profile: bool = False) -> Application:
    """Create an application. Either a new resume file or the profile's saved resume is used;
    in both cases the application gets its *own copy*, so later profile changes never break it."""
    if getattr(user, "role", None) != User.Role.CANDIDATE:
        raise ApplicationError("Only candidate accounts can apply. Please sign in with your candidate account.")
    if not job.is_open:
        raise ApplicationError("This job is no longer accepting applications.")
    profile = profile_for(user)
    if resume_file is None and not profile.resume:
        raise ApplicationError("Please upload your resume.")

    with transaction.atomic():
        if Application.objects.select_for_update().filter(job=job, candidate=user).exists():
            raise ApplicationError("You've already applied for this job.")
        app = Application(job=job, candidate=user, full_name=user.get_full_name() or user.email, email=user.email, **data)
        if resume_file is not None:
            app.resume_name = clean_display_name(resume_file.name)
            app.resume.save(resume_file.name, resume_file, save=False)
        else:
            with profile.resume.open("rb") as fh:
                app.resume.save(profile.resume.name, ContentFile(fh.read()), save=False)
            app.resume_name = profile.resume_name or "resume" + profile.resume.name[-4:]
        try:
            app.save()
        except IntegrityError:  # two tabs submitting at the same moment
            app.resume.delete(save=False)
            raise ApplicationError("You've already applied for this job.")
        ApplicationEvent.objects.create(application=app, to_status=app.status, actor=user, actor_label="Candidate",
                                        note="Applied online", candidate_notified=True)
        _refresh_profile(profile, app, resume_file if save_resume_to_profile else None)
        transaction.on_commit(lambda: _after_apply(app))
    return app


def _refresh_profile(profile: CandidateProfile, app: Application, new_resume):
    """Keep the profile up to date so the next application is pre-filled."""
    profile.phone, profile.city = app.phone, app.city
    profile.experience_years = app.experience_years
    if app.linkedin_url:
        profile.linkedin_url = app.linkedin_url
    if new_resume is not None or not profile.resume:
        with app.resume.open("rb") as fh:
            profile.resume.save(app.resume.name, ContentFile(fh.read()), save=False)
        profile.resume_name = app.resume_name
    profile.save()


def _after_apply(app: Application):
    send_candidate_email(app, "received")
    if settings.ADMIN_ALERT_EMAILS:
        url = settings.SITE_URL.rstrip("/") + reverse("jobs:manage-application", args=[app.pk])
        try:
            EmailMultiAlternatives(
                f"New application: {app.job.title} at {app.job.company} · {app.full_name}",
                f"{app.full_name} ({format(app.experience_years.normalize(), 'f')} yrs, {app.city}) applied for {app.job.title}."
                f"\n\nReview: {url}",
                settings.DEFAULT_FROM_EMAIL, settings.ADMIN_ALERT_EMAILS,
            ).send()
        except Exception:
            log.exception("admin notification failed for %s", app.reference)


def withdraw(app: Application, user) -> Application:
    if app.candidate_id != user.pk:
        raise ApplicationError("This isn't your application.")
    if not app.can_withdraw:
        raise ApplicationError("This application can no longer be withdrawn.")
    return change_status(app, S.WITHDRAWN, by=user, actor_label="Candidate", note="Withdrawn by the candidate",
                         notify=False, enforce=False)


@transaction.atomic
def change_status(app: Application, new: str, *, by=None, note: str = "", notify: bool = True,
                  actor_label: str | None = None, enforce: bool = True) -> Application:
    locked = Application.objects.select_for_update().get(pk=app.pk)
    old = locked.status
    if new == old:
        return locked
    if new not in S.values:
        raise ApplicationError("Unknown status.")
    if enforce and new not in ALLOWED_MOVES.get(old, set()):
        raise ApplicationError(f"An application that is “{S(old).label}” can't move to “{S(new).label}”.")
    locked.status, locked.status_changed_at = new, timezone.now()
    locked.save(update_fields=["status", "status_changed_at", "updated_at"])
    will_notify = notify and new in NOTIFY
    ApplicationEvent.objects.create(
        application=locked, from_status=old, to_status=new, actor=by, note=note.strip()[:1000],
        actor_label=actor_label or ((by.get_full_name() or by.get_username()) if by else "System"),
        candidate_notified=will_notify,
    )
    if will_notify:
        transaction.on_commit(lambda: send_candidate_email(locked, new, note=note))
    app.status = new
    return locked


# --- Jobs (staff) --------------------------------------------------------------------------
def set_job_status(job: Job, status: str) -> Job:
    job.status = status
    if status == Job.Status.PUBLISHED and not job.published_at:
        job.published_at = timezone.now()
    job.save(update_fields=["status", "published_at", "updated_at"])
    return job


@transaction.atomic
def delete_job(job: Job) -> int:
    """Delete a job and its applications. Resume files are removed after commit (see signals)."""
    n = job.applications.count()
    job.delete()
    return n


# --- Email --------------------------------------------------------------------------------
SUBJECTS = {
    "received": "Application received: {job} at {company}",
    S.SHORTLISTED: "You've been shortlisted: {job} at {company}",
    S.INTERVIEW: "Interview invitation: {job} at {company}",
    S.OFFERED: "Job offer: {job} at {company}",
    S.REJECTED: "An update on your application: {job} at {company}",
}


def send_candidate_email(app: Application, kind: str, note: str = "") -> bool:
    ctx = {"a": app, "kind": kind, "note": note, "site_name": settings.SITE_NAME,
           "site_url": settings.SITE_URL.rstrip("/")}
    subject = SUBJECTS[kind].format(job=app.job.title, company=app.job.company)
    try:
        msg = EmailMultiAlternatives(subject, render_to_string("emails/application.txt", ctx), settings.DEFAULT_FROM_EMAIL, [app.email])
        msg.attach_alternative(render_to_string("emails/application.html", ctx), "text/html")
        msg.send()
        return True
    except Exception:  # never lose an application because email is down
        log.exception("candidate email failed for %s", app.reference)
        return False
