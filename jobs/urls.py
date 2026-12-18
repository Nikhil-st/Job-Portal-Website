from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy

from . import views

app_name = "jobs"

urlpatterns = [
    # Public
    path("", views.job_list, name="jobs"),
    path("jobs/<slug:slug>/", views.job_detail, name="job"),
    # Candidate accounts
    path("register/", views.register, name="register"),
    path("login/", views.CandidateLoginView.as_view(), name="login"),
    path("logout/", views.logout_view, name="logout"),
    path("password-reset/", views.ResetView.as_view(), name="password-reset"),
    path("password-reset/sent/", auth_views.PasswordResetDoneView.as_view(
        template_name="jobs/auth/password_reset_done.html"), name="password-reset-done"),
    path("password-reset/<uidb64>/<token>/", auth_views.PasswordResetConfirmView.as_view(
        template_name="jobs/auth/password_reset_confirm.html",
        success_url=reverse_lazy("jobs:password-reset-complete")), name="password-reset-confirm"),
    path("password-reset/complete/", auth_views.PasswordResetCompleteView.as_view(
        template_name="jobs/auth/password_reset_complete.html"), name="password-reset-complete"),
    # Candidate area
    path("jobs/<slug:slug>/apply/", views.apply, name="apply"),
    path("applications/<str:reference>/submitted/", views.submitted, name="submitted"),
    path("applications/<str:reference>/withdraw/", views.withdraw_view, name="withdraw"),
    path("my-applications/", views.my_applications, name="my-applications"),
    path("profile/", views.profile_view, name="profile"),
    path("profile/resume/", views.profile_resume, name="profile-resume"),
    path("resumes/<int:pk>/", views.application_resume, name="resume"),
    # Admin area
    path("manage/", views.manage_jobs, name="manage-jobs"),
    path("manage/jobs/new/", views.job_create, name="job-create"),
    path("manage/jobs/<int:pk>/edit/", views.job_edit, name="job-edit"),
    path("manage/jobs/<int:pk>/status/", views.job_status, name="job-status"),
    path("manage/jobs/<int:pk>/delete/", views.job_delete, name="job-delete"),
    path("manage/applicants/", views.applicants, name="applicants"),
    path("manage/applicants/<int:pk>/", views.application_detail, name="manage-application"),
    path("manage/applicants/<int:pk>/status/", views.application_status, name="application-status"),
    path("manage/applicants/<int:pk>/notes/", views.application_notes, name="application-notes"),
]
