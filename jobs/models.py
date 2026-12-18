import secrets

from django.conf import settings
from django.core.validators import MaxValueValidator, MinValueValidator
from django.db import models
from django.urls import reverse
from django.utils import timezone
from django.utils.text import slugify

from .storage import private_storage
from .validators import ResumePath, validate_resume


class JobQuerySet(models.QuerySet):
    def open(self):
        """Published and still accepting applications."""
        today = timezone.localdate()
        return self.filter(status=Job.Status.PUBLISHED).filter(models.Q(deadline__isnull=True) | models.Q(deadline__gte=today))


class Job(models.Model):
    class Status(models.TextChoices):
        DRAFT = "draft", "Draft"
        PUBLISHED = "published", "Published"
        CLOSED = "closed", "Closed"

    class Category(models.TextChoices):
        IT = "it", "IT & software"
        DATA = "data", "Data & analytics"
        SALES = "sales", "Sales"
        MARKETING = "marketing", "Marketing"
        SUPPORT = "support", "Customer support"
        OPERATIONS = "operations", "Operations"
        FINANCE = "finance", "Finance & accounts"
        HR = "hr", "HR & recruitment"
        DESIGN = "design", "Design"

    class EmploymentType(models.TextChoices):
        FULL_TIME = "FULL_TIME", "Full-time"
        PART_TIME = "PART_TIME", "Part-time"
        CONTRACT = "CONTRACTOR", "Contract"
        INTERN = "INTERN", "Internship"

    class WorkMode(models.TextChoices):
        ONSITE = "onsite", "On-site"
        HYBRID = "hybrid", "Hybrid"
        REMOTE = "remote", "Remote"

    class Shift(models.TextChoices):
        DAY = "day", "Day shift"
        NIGHT = "night", "Night shift"
        ROTATIONAL = "rotational", "Rotational shifts"

    title = models.CharField("designation", max_length=120)
    company = models.CharField("company name", max_length=120, db_index=True)
    slug = models.SlugField(max_length=180, unique=True, blank=True)
    category = models.CharField(max_length=20, choices=Category.choices, db_index=True)
    location = models.CharField(max_length=120, help_text="City, e.g. Bengaluru. Use “Remote” for remote-only jobs.")
    work_mode = models.CharField(max_length=10, choices=WorkMode.choices, default=WorkMode.ONSITE)
    employment_type = models.CharField(max_length=12, choices=EmploymentType.choices, default=EmploymentType.FULL_TIME)
    shift = models.CharField(max_length=12, choices=Shift.choices, default=Shift.DAY)
    experience_min = models.PositiveSmallIntegerField("minimum experience (years)", default=0, validators=[MaxValueValidator(40)])
    experience_max = models.PositiveSmallIntegerField("maximum experience (years)", default=3, validators=[MaxValueValidator(40)])
    salary_min = models.DecimalField("minimum salary (₹ lakh per year)", max_digits=5, decimal_places=1, null=True, blank=True,
                                     validators=[MinValueValidator(0)])
    salary_max = models.DecimalField("maximum salary (₹ lakh per year)", max_digits=5, decimal_places=1, null=True, blank=True,
                                     validators=[MinValueValidator(0)])
    openings = models.PositiveSmallIntegerField(default=1, validators=[MinValueValidator(1), MaxValueValidator(500)])
    summary = models.CharField(max_length=220, help_text="One or two sentences shown on the job card")
    description = models.TextField("responsibilities", help_text="Start lines with “- ” to make a bulleted list")
    requirements = models.TextField(help_text="Start lines with “- ” to make a bulleted list")
    benefits = models.TextField(blank=True, help_text="Optional. Start lines with “- ” for bullets")
    skills = models.JSONField(default=list, blank=True)
    deadline = models.DateField("application deadline", null=True, blank=True)
    status = models.CharField(max_length=10, choices=Status.choices, default=Status.DRAFT, db_index=True)
    posted_by = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    published_at = models.DateTimeField(null=True, blank=True, db_index=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = JobQuerySet.as_manager()

    class Meta:
        ordering = ["-published_at", "-created_at"]
        indexes = [models.Index(fields=["status", "deadline"])]

    def __str__(self):
        return f"{self.title} at {self.company} ({self.location})"

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(f"{self.title} {self.company} {self.location.split(',')[0]}")[:160] or "job"
            slug, n = base, 2
            while Job.objects.filter(slug=slug).exclude(pk=self.pk).exists():
                slug, n = f"{base}-{n}", n + 1
            self.slug = slug
        if self.status == self.Status.PUBLISHED and not self.published_at:
            self.published_at = timezone.now()
        super().save(*args, **kwargs)

    def get_absolute_url(self):
        return reverse("jobs:job", args=[self.slug])

    @property
    def is_open(self) -> bool:
        return self.status == self.Status.PUBLISHED and (self.deadline is None or self.deadline >= timezone.localdate())

    @property
    def days_left(self):
        if not self.deadline:
            return None
        return (self.deadline - timezone.localdate()).days

    @property
    def experience_label(self) -> str:
        if self.experience_max == 0:
            return "Freshers welcome"
        if self.experience_min == self.experience_max:
            return f"{self.experience_min} yr{'s' if self.experience_min != 1 else ''}"
        return f"{self.experience_min}–{self.experience_max} yrs"

    @property
    def salary_label(self) -> str:
        def fmt(v):
            return format(v.normalize(), "f")  # 12.0 -> "12", 3.5 -> "3.5", 10.0 -> "10" (not "1E+1")

        if self.salary_min and self.salary_max:
            return f"₹{fmt(self.salary_min)}–{fmt(self.salary_max)} LPA"
        if self.salary_min:
            return f"From ₹{fmt(self.salary_min)} LPA"
        if self.salary_max:
            return f"Up to ₹{fmt(self.salary_max)} LPA"
        return ""


class CandidateProfile(models.Model):
    user = models.OneToOneField(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="candidate_profile")
    phone = models.CharField(max_length=20, blank=True)
    city = models.CharField("current city", max_length=80, blank=True)
    headline = models.CharField(max_length=120, blank=True, help_text="e.g. Python developer, 3 years in Django and React")
    experience_years = models.DecimalField("total experience (years)", max_digits=4, decimal_places=1, default=0,
                                           validators=[MinValueValidator(0), MaxValueValidator(50)])
    linkedin_url = models.URLField("LinkedIn profile", blank=True)
    resume = models.FileField(storage=private_storage, upload_to=ResumePath(), blank=True, validators=[validate_resume])
    resume_name = models.CharField(max_length=120, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    def __str__(self):
        return f"Profile of {self.user}"


def make_application_reference() -> str:
    return "APP-" + "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(6))


class Application(models.Model):
    class Status(models.TextChoices):
        SUBMITTED = "submitted", "Submitted"
        SHORTLISTED = "shortlisted", "Shortlisted"
        INTERVIEW = "interview", "Interview scheduled"
        OFFERED = "offered", "Offer made"
        HIRED = "hired", "Hired"
        REJECTED = "rejected", "Not selected"
        WITHDRAWN = "withdrawn", "Withdrawn"

    ACTIVE = (Status.SUBMITTED, Status.SHORTLISTED, Status.INTERVIEW, Status.OFFERED)

    reference = models.CharField(max_length=12, unique=True, default=make_application_reference, editable=False)
    job = models.ForeignKey(Job, on_delete=models.CASCADE, related_name="applications")
    candidate = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="applications")
    # Snapshot of the candidate's details at the time they applied
    full_name = models.CharField(max_length=120)
    email = models.EmailField()
    phone = models.CharField(max_length=20)
    city = models.CharField("current city", max_length=80)
    experience_years = models.DecimalField(max_digits=4, decimal_places=1, validators=[MinValueValidator(0), MaxValueValidator(50)])
    notice_period_days = models.PositiveSmallIntegerField("notice period (days)", default=0, validators=[MaxValueValidator(180)])
    expected_salary = models.DecimalField("expected salary (₹ lakh per year)", max_digits=5, decimal_places=1, null=True, blank=True,
                                          validators=[MinValueValidator(0)])
    linkedin_url = models.URLField(blank=True)
    cover_letter = models.TextField(blank=True, max_length=3000)
    resume = models.FileField(storage=private_storage, upload_to=ResumePath(), validators=[validate_resume])
    resume_name = models.CharField(max_length=120)
    status = models.CharField(max_length=12, choices=Status.choices, default=Status.SUBMITTED, db_index=True)
    staff_notes = models.TextField(blank=True, help_text="Internal. Never shown to the candidate.")
    status_changed_at = models.DateTimeField(default=timezone.now)
    created_at = models.DateTimeField(auto_now_add=True, db_index=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        constraints = [models.UniqueConstraint(fields=["job", "candidate"], name="one_application_per_job")]

    def __str__(self):
        return f"{self.reference} · {self.full_name} → {self.job.title}"

    @property
    def can_withdraw(self) -> bool:
        return self.status in (self.Status.SUBMITTED, self.Status.SHORTLISTED, self.Status.INTERVIEW)

    @property
    def is_new(self) -> bool:
        return self.status == self.Status.SUBMITTED


class ApplicationEvent(models.Model):
    """History of status changes, for admins reviewing applicants."""

    application = models.ForeignKey(Application, on_delete=models.CASCADE, related_name="events")
    from_status = models.CharField(max_length=12, blank=True)
    to_status = models.CharField(max_length=12)
    actor = models.ForeignKey(settings.AUTH_USER_MODEL, null=True, blank=True, on_delete=models.SET_NULL, related_name="+")
    actor_label = models.CharField(max_length=60, default="System")
    note = models.TextField(blank=True, max_length=1000)
    candidate_notified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at", "-id"]

    def get_to_status_display(self):
        return Application.Status(self.to_status).label



class ResumeFile(models.Model):
    """Resume bytes, used only when RESUME_STORAGE="database" (hosts without a persistent disk)."""

    name = models.CharField(max_length=255, unique=True)
    content = models.BinaryField()
    size = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return self.name
