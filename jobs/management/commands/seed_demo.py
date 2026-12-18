import os

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction

from jobs.models import Job
from jobs.seed import seed_demo_data

User = get_user_model()

LOCAL_ADMIN_PASSWORD = "Admin@JobPortal26"  # noqa: S105 - documented local-demo password only


class Command(BaseCommand):
    help = "Create the admin account, sample companies' job openings, candidates and applications."

    def add_arguments(self, parser):
        parser.add_argument(
            "--if-empty", action="store_true",
            help="Do nothing if job openings already exist (safe to run on every deploy).")

    @transaction.atomic
    def handle(self, *args, **opts):
        if opts["if_empty"] and Job.objects.exists():
            self.stdout.write("Data already present; seeding skipped.")
            return
        # On a public deployment set DEMO_ADMIN_PASSWORD so the admin password is never the documented one
        password = os.environ.get("DEMO_ADMIN_PASSWORD") or LOCAL_ADMIN_PASSWORD
        admin, _ = User.objects.get_or_create(username="admin", defaults={
            "email": "admin@jobportal.example", "first_name": "Meera", "last_name": "Iyer",
            "role": User.Role.ADMIN, "is_staff": True, "is_superuser": True})
        admin.set_password(password)
        admin.save()
        seed_demo_data(staff=admin)
        shown = "(from DEMO_ADMIN_PASSWORD)" if password != LOCAL_ADMIN_PASSWORD else password
        self.stdout.write(self.style.SUCCESS(
            f"Seeded. Admin: admin / {shown} · candidates: aditi.sharma@example.com, "
            "rohit.verma@example.com, sneha.kapoor@example.com, imran.khan@example.com, neha.gupta@example.com / Candidate@2026"))
