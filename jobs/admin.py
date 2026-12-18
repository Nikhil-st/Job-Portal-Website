from django.contrib import admin
from django.db.models import Count
from django.urls import reverse
from django.utils.html import format_html

from .models import Application, ApplicationEvent, CandidateProfile, Job


@admin.register(Job)
class JobAdmin(admin.ModelAdmin):
    list_display = ("title", "company", "category", "location", "status", "deadline", "applicant_count", "published_at")
    list_filter = ("status", "category", "work_mode", "employment_type")
    search_fields = ("title", "company", "summary", "location")
    readonly_fields = ("published_at", "created_at", "updated_at", "posted_by")
    prepopulated_fields = {"slug": ("title", "company")}

    def get_queryset(self, request):
        return super().get_queryset(request).annotate(n=Count("applications"))

    @admin.display(description="Applicants", ordering="n")
    def applicant_count(self, obj):
        url = reverse("jobs:applicants") + f"?job={obj.pk}"
        return format_html('<a href="{}">{}</a>', url, obj.n)

    def save_model(self, request, obj, form, change):
        if not obj.posted_by_id:
            obj.posted_by = request.user
        super().save_model(request, obj, form, change)


class EventInline(admin.TabularInline):
    model = ApplicationEvent
    extra = 0
    can_delete = False
    fields = ("created_at", "from_status", "to_status", "actor_label", "note", "candidate_notified")
    readonly_fields = fields

    def has_add_permission(self, request, obj=None):
        return False


@admin.register(Application)
class ApplicationAdmin(admin.ModelAdmin):
    list_display = ("reference", "full_name", "job", "experience_years", "city", "status", "created_at")
    list_filter = ("status", "job__category", "job")
    search_fields = ("reference", "full_name", "email", "phone", "job__title", "job__company")
    date_hierarchy = "created_at"
    inlines = [EventInline]
    # Status changes go through the hiring page so history and candidate emails are never skipped
    readonly_fields = ("reference", "job", "candidate", "full_name", "email", "phone", "city", "experience_years",
                       "notice_period_days", "expected_salary", "linkedin_url", "cover_letter", "resume_link", "status",
                       "status_changed_at", "created_at", "updated_at")
    exclude = ("resume", "resume_name")

    @admin.display(description="Resume")
    def resume_link(self, obj):
        return format_html('<a href="{}">Download {}</a> · <a href="{}">Open hiring page</a>',
                           reverse("jobs:resume", args=[obj.pk]), obj.resume_name,
                           reverse("jobs:manage-application", args=[obj.pk]))

    def has_add_permission(self, request):
        return False


@admin.register(CandidateProfile)
class CandidateProfileAdmin(admin.ModelAdmin):
    list_display = ("user", "phone", "city", "experience_years", "updated_at")
    search_fields = ("user__email", "user__first_name", "user__last_name", "phone")
    exclude = ("resume",)
    readonly_fields = ("resume_name",)
