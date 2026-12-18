from django.contrib.auth.models import AbstractUser
from django.db import models


class User(AbstractUser):
    """Custom user from day one, so new fields never need a painful migration later.

    Candidates sign in with their email (stored as the username, lower-cased).
    Administrators are staff users (is_staff) with the admin role: they post jobs and review applicants.
    """

    class Role(models.TextChoices):
        CANDIDATE = "candidate", "Candidate"
        ADMIN = "admin", "Admin"

    role = models.CharField(max_length=12, choices=Role.choices, default=Role.CANDIDATE, db_index=True)

    @property
    def is_candidate(self) -> bool:
        return self.role == self.Role.CANDIDATE
