from django.contrib import admin
from django.contrib.sitemaps import Sitemap
from django.contrib.sitemaps.views import sitemap
from django.urls import include, path
from django.views.generic import RedirectView
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView

from core.views import healthz, robots_txt
from jobs.models import Job
from jobs.views import JobListAPI


class JobSitemap(Sitemap):
    changefreq = "daily"
    priority = 0.8
    protocol = "https"

    def items(self):
        return Job.objects.open().order_by("slug")

    def lastmod(self, obj):
        return obj.updated_at


admin.site.site_header = "JobPortal admin"
admin.site.site_title = "JobPortal admin"

urlpatterns = [
    path("", include("jobs.urls")),
    path("api/v1/jobs/", JobListAPI.as_view(), name="api-jobs"),
    path("api/v1/schema/", SpectacularAPIView.as_view(), name="schema"),
    path("api/v1/docs/", SpectacularSwaggerView.as_view(url_name="schema"), name="docs"),
    path("sitemap.xml", sitemap, {"sitemaps": {"jobs": JobSitemap}}, name="django.contrib.sitemaps.views.sitemap"),
    path("robots.txt", robots_txt),
    path("favicon.ico", RedirectView.as_view(url="/static/favicon.svg", permanent=True)),
    path("healthz", healthz),
    path("admin/", admin.site.urls),
]
