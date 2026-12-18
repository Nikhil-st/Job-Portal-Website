import csv
import mimetypes
from datetime import timedelta
from functools import wraps
from pathlib import Path

from django.conf import settings
from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth import views as auth_views
from django.core.paginator import Paginator
from django.db.models import Case, Count, IntegerField, Q, Value, When
from django.http import FileResponse, Http404, HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse, reverse_lazy
from django.utils import timezone
from django.utils.http import url_has_allowed_host_and_scheme
from django.views.decorators.http import require_POST
from drf_spectacular.utils import extend_schema
from rest_framework import generics, serializers
from rest_framework.permissions import AllowAny
from rest_framework.throttling import ScopedRateThrottle

from core import seo
from core.ratelimit import too_many

from .forms import ApplyForm, CandidateLoginForm, CandidateRegisterForm, JobForm, NotesForm, ProfileForm, StatusForm
from .models import Application, Job
from .services import (
    ALLOWED_MOVES,
    ApplicationError,
    apply_to_job,
    change_status,
    delete_job,
    profile_for,
    register_candidate,
    search_jobs,
    set_job_status,
    withdraw,
)

User = get_user_model()


def _safe_next(request, default):
    nxt = request.POST.get("next") or request.GET.get("next") or ""
    return nxt if url_has_allowed_host_and_scheme(nxt, {request.get_host()}, require_https=request.is_secure()) else default


def candidate_required(view):
    """Signed-in candidate accounts only. Admins are told why, not shown an error."""
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"{reverse('jobs:login')}?next={request.get_full_path()}")
        if request.user.role != User.Role.CANDIDATE:
            messages.error(request, "That page is for job candidates. You're signed in with an admin account.")
            return redirect("jobs:jobs")
        return view(request, *args, **kwargs)
    return wrapper


def staff_required(view):
    @wraps(view)
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"{reverse('jobs:login')}?next={request.get_full_path()}")
        if not (request.user.is_active and request.user.is_staff):
            messages.error(request, "That page is for administrators.")
            return redirect("jobs:jobs")
        return view(request, *args, **kwargs)
    return wrapper


def _int_or_none(v):
    try:
        return max(0, min(int(v), 40))
    except (TypeError, ValueError):
        return None


# --- Public ------------------------------------------------------------------------------
def job_list(request):
    q = " ".join(request.GET.get("q", "").split())[:100]
    filters = {k: request.GET.get(k, "")[:60] for k in ("category", "location", "work_mode", "employment_type")}
    if filters["category"] not in Job.Category.values:
        filters["category"] = ""
    if filters["work_mode"] not in Job.WorkMode.values:
        filters["work_mode"] = ""
    if filters["employment_type"] not in Job.EmploymentType.values:
        filters["employment_type"] = ""
    exp = _int_or_none(request.GET.get("experience"))
    jobs = search_jobs(q, experience=exp, **filters).annotate(n_applicants=Count("applications"))
    page = Paginator(jobs, 10).get_page(request.GET.get("page"))
    keep = request.GET.copy()
    keep.pop("page", None)
    applied = set()
    if request.user.is_authenticated:
        applied = set(Application.objects.filter(candidate=request.user).values_list("job_id", flat=True))
    open_jobs = Job.objects.open()
    return render(request, "jobs/job_list.html", {
        "page": page, "q": q, "filters": filters, "experience": exp, "total": page.paginator.count,
        "querystring": keep.urlencode(), "applied": applied,
        "categories": [(v, label, n) for v, label in Job.Category.choices
                        if (n := open_jobs.filter(category=v).count())],
        "locations": sorted(set(open_jobs.values_list("location", flat=True))),
        "work_modes": Job.WorkMode.choices, "types": Job.EmploymentType.choices,
        "open_count": open_jobs.count(),
        "company_count": open_jobs.values("company").distinct().count(),
        "robots_noindex": bool(q),
        "meta": seo.meta(f"Jobs matching {q}" if q else f"{settings.SITE_NAME}: find jobs and apply online",
                         "Search jobs by designation, skill or company across India and remote. Create an account and apply in minutes.",
                         reverse("jobs:jobs")),
    })


def job_detail(request, slug):
    job = get_object_or_404(Job, slug=slug)
    if job.status == Job.Status.DRAFT and not request.user.is_staff:
        raise Http404  # drafts are visible to admins only, as a preview
    application = None
    if request.user.is_authenticated:
        application = Application.objects.filter(job=job, candidate=request.user).first()
    similar = Job.objects.open().filter(category=job.category).exclude(pk=job.pk)[:3]
    return render(request, "jobs/job_detail.html", {
        "job": job, "application": application, "similar": similar,
        "meta": seo.meta(f"{job.title} at {job.company}"[:60], job.summary, job.get_absolute_url()),
        "jsonld": seo.render_jsonld(_job_posting_schema(job)) if job.is_open else "",
        "crumbs": [("Jobs", reverse("jobs:jobs")), (job.title, job.get_absolute_url())],
    })


def _job_posting_schema(job: Job) -> dict:
    """Google for Jobs structured data, so openings can appear in Google's job search."""
    city = job.location.split(",")[0].strip()
    data = {
        "@context": "https://schema.org", "@type": "JobPosting", "title": job.title,
        "description": f"<p>{job.summary}</p><p>{job.description}</p><p>{job.requirements}</p>".replace("\n", "<br>"),
        "datePosted": (job.published_at or job.created_at).date().isoformat(),
        "employmentType": job.employment_type,
        "hiringOrganization": {"@type": "Organization", "name": job.company},
        "identifier": {"@type": "PropertyValue", "name": settings.SITE_NAME, "value": str(job.pk)},
        "directApply": True,
    }
    if job.deadline:
        data["validThrough"] = f"{job.deadline.isoformat()}T23:59:59+05:30"
    if job.work_mode == Job.WorkMode.REMOTE:
        data["jobLocationType"] = "TELECOMMUTE"
        data["applicantLocationRequirements"] = {"@type": "Country", "name": "India"}
    else:
        data["jobLocation"] = {"@type": "Place", "address": {"@type": "PostalAddress", "addressLocality": city, "addressCountry": "IN"}}
    if job.salary_min or job.salary_max:
        value = {"@type": "QuantitativeValue", "unitText": "YEAR"}
        if job.salary_min:
            value["minValue"] = int(job.salary_min * 100000)
        if job.salary_max:
            value["maxValue"] = int(job.salary_max * 100000)
        data["baseSalary"] = {"@type": "MonetaryAmount", "currency": "INR", "value": value}
    return data


# --- Accounts -------------------------------------------------------------------------------
def register(request):
    if request.user.is_authenticated:
        return redirect("jobs:my-applications")
    form = CandidateRegisterForm(request.POST or None)
    if request.method == "POST":
        if too_many(request, "register", limit=8, window_seconds=3600):
            form.is_valid()
            form.add_error(None, "Too many sign-up attempts from your connection. Please try again later.")
        elif form.is_valid():
            d = form.cleaned_data
            user = register_candidate(full_name=d["full_name"], email=d["email"], password=d["password1"], phone=d["phone"])
            login(request, user, backend="accounts.backends.EmailOrUsernameBackend")
            messages.success(request, f"Welcome, {user.first_name}! Your account is ready.")
            return redirect(_safe_next(request, reverse("jobs:jobs")))
    return render(request, "jobs/auth/register.html", {
        "form": form, "next": _safe_next(request, ""), "robots_noindex": True,
        "meta": seo.meta("Create your candidate account", "Sign up to apply for jobs.", reverse("jobs:register"))})


class CandidateLoginView(auth_views.LoginView):
    template_name = "jobs/auth/login.html"
    authentication_form = CandidateLoginForm
    redirect_authenticated_user = True
    extra_context = {"robots_noindex": True}

    def get_default_redirect_url(self):
        # admins land on their dashboard, candidates on the job board
        if self.request.user.is_staff:
            return reverse("jobs:manage-jobs")
        return reverse("jobs:jobs")

    def post(self, request, *args, **kwargs):
        # 10 attempts per 15 minutes per IP: slows down password guessing
        if too_many(request, "login", limit=10, window_seconds=900):
            form = self.get_form()
            form.is_valid()
            form.errors.clear()
            form.add_error(None, "Too many sign-in attempts. Please wait 15 minutes, or reset your password.")
            return self.form_invalid(form)
        return super().post(request, *args, **kwargs)


@require_POST
def logout_view(request):
    logout(request)
    messages.success(request, "You've been signed out.")
    return redirect("jobs:jobs")


class ResetView(auth_views.PasswordResetView):
    template_name = "jobs/auth/password_reset.html"
    email_template_name = "emails/password_reset.txt"
    subject_template_name = "emails/password_reset_subject.txt"
    success_url = reverse_lazy("jobs:password-reset-done")
    extra_context = {"robots_noindex": True}
    extra_email_context = {"site_name": settings.SITE_NAME}

    def form_valid(self, form):
        if too_many(self.request, "reset", limit=5, window_seconds=3600):
            return redirect(self.success_url)  # same response either way: don't reveal which emails exist
        return super().form_valid(form)


# --- Candidate area ---------------------------------------------------------------------------
@candidate_required
def apply(request, slug):
    job = get_object_or_404(Job, slug=slug)
    if Application.objects.filter(job=job, candidate=request.user).exists():
        messages.info(request, "You've already applied for this job.")
        return redirect("jobs:my-applications")
    if not job.is_open:
        messages.error(request, "This job is no longer accepting applications.")
        return redirect(job.get_absolute_url())
    profile = profile_for(request.user)
    kwargs = {"has_saved_resume": bool(profile.resume), "saved_resume_name": profile.resume_name}
    if request.method == "POST":
        form = ApplyForm(request.POST, request.FILES, **kwargs)
        if form.is_valid():
            d = form.cleaned_data
            data = {k: d[k] for k in ApplyForm.Meta.fields}
            try:
                app = apply_to_job(job, request.user, data, resume_file=d["resume_file"],
                                   save_resume_to_profile=d.get("save_to_profile", False))
            except ApplicationError as exc:
                messages.error(request, str(exc))
                return redirect(job.get_absolute_url())
            return redirect("jobs:submitted", reference=app.reference)
    else:
        form = ApplyForm(initial={"phone": profile.phone, "city": profile.city,
                                  "experience_years": profile.experience_years.normalize() if profile.experience_years else None,
                                  "linkedin_url": profile.linkedin_url, "resume_choice": "saved"}, **kwargs)
    return render(request, "jobs/apply.html", {
        "job": job, "form": form, "robots_noindex": True,
        "crumbs": [("Jobs", reverse("jobs:jobs")), (job.title, job.get_absolute_url()), ("Apply", request.path)]})


@candidate_required
def submitted(request, reference):
    app = get_object_or_404(Application.objects.select_related("job"), reference=reference, candidate=request.user)
    return render(request, "jobs/submitted.html", {"a": app, "robots_noindex": True})


@candidate_required
def my_applications(request):
    apps = Application.objects.filter(candidate=request.user).select_related("job")
    return render(request, "jobs/my_applications.html", {
        "apps": apps, "robots_noindex": True, "profile": profile_for(request.user),
        "crumbs": [("Jobs", reverse("jobs:jobs")), ("My applications", request.path)]})


@candidate_required
@require_POST
def withdraw_view(request, reference):
    app = get_object_or_404(Application, reference=reference, candidate=request.user)
    try:
        withdraw(app, request.user)
        messages.success(request, f"Your application for {app.job.title} has been withdrawn.")
    except ApplicationError as exc:
        messages.error(request, str(exc))
    return redirect("jobs:my-applications")


@candidate_required
def profile_view(request):
    profile = profile_for(request.user)
    form = ProfileForm(request.POST or None, request.FILES or None, instance=profile,
                       initial={"full_name": request.user.get_full_name()})
    if request.method == "POST" and form.is_valid():
        first, _, last = form.cleaned_data["full_name"].partition(" ")
        request.user.first_name, request.user.last_name = first, last.strip()
        request.user.save(update_fields=["first_name", "last_name"])
        profile = form.save(commit=False)
        if f := form.cleaned_data.get("new_resume"):
            from .validators import clean_display_name

            profile.resume_name = clean_display_name(f.name)
            profile.resume.save(f.name, f, save=False)
        profile.save()
        messages.success(request, "Your profile has been updated.")
        return redirect("jobs:profile")
    return render(request, "jobs/profile.html", {
        "form": form, "profile": profile, "robots_noindex": True,
        "crumbs": [("Jobs", reverse("jobs:jobs")), ("My profile", request.path)]})


# --- Resume downloads (permission-checked) -------------------------------------------------
def _file_response(field_file, display_name):
    ctype = mimetypes.guess_type(display_name)[0] or "application/octet-stream"
    try:
        fh = field_file.open("rb")
    except FileNotFoundError:
        raise Http404("File missing")
    resp = FileResponse(fh, as_attachment=True, filename=display_name, content_type=ctype)
    resp["X-Content-Type-Options"] = "nosniff"
    resp["Cache-Control"] = "private, no-store"
    resp["Content-Security-Policy"] = "default-src 'none'; sandbox"
    return resp


def application_resume(request, pk):
    """The candidate who applied, or an admin. Everyone else gets a 404 (not 403),
    so the URL doesn't confirm that an application exists."""
    if not request.user.is_authenticated:
        return redirect(f"{reverse('jobs:login')}?next={request.get_full_path()}")
    app = get_object_or_404(Application, pk=pk)
    if not (request.user.is_staff or app.candidate_id == request.user.pk):
        raise Http404
    return _file_response(app.resume, app.resume_name)


@candidate_required
def profile_resume(request):
    profile = profile_for(request.user)
    if not profile.resume:
        raise Http404
    return _file_response(profile.resume, profile.resume_name or Path(profile.resume.name).name)


# --- Admin area ----------------------------------------------------------------------------
@staff_required
def manage_jobs(request):
    jobs = Job.objects.annotate(
        n_total=Count("applications"),
        n_new=Count("applications", filter=Q(applications__status=Application.Status.SUBMITTED)),
    ).annotate(order=Case(When(status=Job.Status.PUBLISHED, then=Value(0)), When(status=Job.Status.DRAFT, then=Value(1)),
                          default=Value(2), output_field=IntegerField())
    ).order_by("order", "-published_at", "-created_at")
    status = request.GET.get("status", "")
    if status in Job.Status.values:
        jobs = jobs.filter(status=status)
    week = timezone.now() - timedelta(days=7)
    stats = {
        "open": Job.objects.open().count(),
        "applicants": Application.objects.count(),
        "new_week": Application.objects.filter(created_at__gte=week).count(),
        "to_review": Application.objects.filter(status=Application.Status.SUBMITTED).count(),
        "interviews": Application.objects.filter(status=Application.Status.INTERVIEW).count(),
    }
    return render(request, "jobs/manage/jobs.html", {"jobs": jobs, "stats": stats, "status": status,
                                                        "statuses": Job.Status.choices, "robots_noindex": True})


@staff_required
def job_create(request):
    return _job_form(request, Job(posted_by=request.user, status=Job.Status.PUBLISHED))


@staff_required
def job_edit(request, pk):
    return _job_form(request, get_object_or_404(Job, pk=pk))


def _job_form(request, job):
    creating = job.pk is None
    form = JobForm(request.POST or None, instance=job)
    if request.method == "POST" and form.is_valid():
        job = form.save()
        messages.success(request, f"“{job.title}” {'created' if creating else 'saved'}"
                                  f"{' and published' if job.status == Job.Status.PUBLISHED else ''}.")
        return redirect("jobs:manage-jobs")
    return render(request, "jobs/manage/job_form.html", {
        "form": form, "job": job, "creating": creating, "robots_noindex": True,
        "crumbs": [("Admin", reverse("jobs:manage-jobs")), ("New job" if creating else job.title, request.path)]})


@staff_required
@require_POST
def job_status(request, pk):
    job = get_object_or_404(Job, pk=pk)
    status = request.POST.get("status")
    if status in Job.Status.values:
        if status == Job.Status.PUBLISHED and job.deadline and job.deadline < timezone.localdate():
            messages.error(request, "The deadline has passed. Edit the job and move the deadline forward first.")
        else:
            set_job_status(job, status)
            messages.success(request, f"“{job.title}” is now {job.get_status_display().lower()}.")
    return redirect(_safe_next(request, reverse("jobs:manage-jobs")))


@staff_required
def job_delete(request, pk):
    job = get_object_or_404(Job.objects.annotate(n=Count("applications")), pk=pk)
    if request.method == "POST":
        title = job.title
        n = delete_job(job)
        messages.success(request, f"“{title}” deleted" + (f", along with {n} application{'s' if n != 1 else ''}." if n else "."))
        return redirect("jobs:manage-jobs")
    return render(request, "jobs/manage/job_delete.html", {"job": job, "robots_noindex": True})


@staff_required
def applicants(request):
    qs = Application.objects.select_related("job")
    job = None
    if job_id := request.GET.get("job"):
        job = get_object_or_404(Job, pk=job_id) if job_id.isdigit() else None
        if job:
            qs = qs.filter(job=job)
    if q := " ".join(request.GET.get("q", "").split())[:100]:
        qs = qs.filter(Q(full_name__icontains=q) | Q(email__icontains=q) | Q(phone__icontains=q) | Q(city__icontains=q)
                       | Q(reference__icontains=q) | Q(job__title__icontains=q) | Q(job__company__icontains=q))
    status = request.GET.get("status", "")
    if status in Application.Status.values:
        qs = qs.filter(status=status)
    sort = {"exp": "-experience_years", "notice": "notice_period_days", "oldest": "created_at"}.get(request.GET.get("sort"), "-created_at")
    qs = qs.order_by(sort, "-created_at")
    if request.GET.get("export") == "csv":
        return _applicants_csv(qs)
    page = Paginator(qs, 25).get_page(request.GET.get("page"))
    keep = request.GET.copy()
    keep.pop("page", None)
    counts = dict((job.applications if job else Application.objects).values_list("status").annotate(n=Count("id")))
    return render(request, "jobs/manage/applicants.html", {
        "page": page, "job": job, "q": q, "status": status, "sort": request.GET.get("sort", ""),
        "statuses": [(v, label, counts.get(v, 0)) for v, label in Application.Status.choices],
        "jobs": Job.objects.order_by("title", "company"), "querystring": keep.urlencode(), "robots_noindex": True,
        "crumbs": [("Admin", reverse("jobs:manage-jobs")), (job.title if job else "All applicants", request.path)]})


@staff_required
def application_detail(request, pk):
    app = get_object_or_404(Application.objects.select_related("job", "candidate"), pk=pk)
    others = Application.objects.filter(candidate=app.candidate).exclude(pk=app.pk).select_related("job")
    return render(request, "jobs/manage/application.html", {
        "a": app, "events": app.events.select_related("actor"), "others": others,
        "status_form": StatusForm(allowed=ALLOWED_MOVES.get(app.status, set())),
        "notes_form": NotesForm(initial={"staff_notes": app.staff_notes}), "robots_noindex": True,
        "crumbs": [("Admin", reverse("jobs:manage-jobs")),
                   (app.job.title, f"{reverse('jobs:applicants')}?job={app.job_id}"), (app.full_name, request.path)]})


@staff_required
@require_POST
def application_status(request, pk):
    app = get_object_or_404(Application, pk=pk)
    form = StatusForm(request.POST)
    if form.is_valid():
        d = form.cleaned_data
        try:
            change_status(app, d["status"], by=request.user, note=d["note"], notify=d["notify"])
            emailed = d["notify"] and d["status"] in {"shortlisted", "interview", "offered", "rejected"}
            messages.success(request, f"{app.full_name}: {app.get_status_display()}." + (" Candidate emailed." if emailed else ""))
        except ApplicationError as exc:
            messages.error(request, str(exc))
    return redirect("jobs:manage-application", pk=pk)


@staff_required
@require_POST
def application_notes(request, pk):
    app = get_object_or_404(Application, pk=pk)
    form = NotesForm(request.POST)
    if form.is_valid():
        app.staff_notes = form.cleaned_data["staff_notes"]
        app.save(update_fields=["staff_notes", "updated_at"])
        messages.success(request, "Notes saved.")
    return redirect("jobs:manage-application", pk=pk)


def _applicants_csv(qs):
    resp = HttpResponse(content_type="text/csv")
    resp["Content-Disposition"] = 'attachment; filename="applicants.csv"'
    w = csv.writer(resp)
    w.writerow(["Reference", "Name", "Email", "Phone", "City", "Job", "Company", "Experience (yrs)", "Notice (days)",
                "Expected (LPA)", "Status", "Applied"])
    for a in qs.iterator():
        row = [a.reference, a.full_name, a.email, a.phone, a.city, a.job.title, a.job.company, a.experience_years, a.notice_period_days,
               a.expected_salary or "", a.get_status_display(), a.created_at.strftime("%Y-%m-%d %H:%M")]
        w.writerow(["'" + str(c) if str(c)[:1] in "=+-@" else c for c in row])  # block spreadsheet formula injection
    return resp


# --- API -------------------------------------------------------------------------------------
class JobSuggestSerializer(serializers.ModelSerializer):
    label = serializers.CharField(source="title")
    meta = serializers.SerializerMethodField()
    url = serializers.CharField(source="get_absolute_url")

    class Meta:
        model = Job
        fields = ["id", "label", "meta", "url", "category", "location", "work_mode", "experience_min", "experience_max"]

    def get_meta(self, job) -> str:
        return f"{job.company} · {job.location} · {job.experience_label}"


@extend_schema(summary="Search open jobs by designation (public)")
class JobListAPI(generics.ListAPIView):
    serializer_class = JobSuggestSerializer
    permission_classes = [AllowAny]
    throttle_classes = [ScopedRateThrottle]
    throttle_scope = "suggest"
    queryset = Job.objects.none()

    def get_queryset(self):
        return search_jobs(" ".join(self.request.query_params.get("q", "").split())[:100])
