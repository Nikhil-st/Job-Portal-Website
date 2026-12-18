from django.contrib.auth import get_user_model
from django.contrib.auth.backends import ModelBackend
from django.db.models import Q


class EmailOrUsernameBackend(ModelBackend):
    """Sign in with email (candidates) or username (HR staff), case-insensitively."""

    def authenticate(self, request, username=None, password=None, **kwargs):
        if not username or not password:
            return None
        User = get_user_model()
        value = username.strip()
        user = User.objects.filter(Q(username__iexact=value) | Q(email__iexact=value)).order_by("id").first()
        if user is None:
            User().set_password(password)  # same work as a real check: don't reveal which accounts exist by timing
            return None
        if user.check_password(password) and self.user_can_authenticate(user):
            return user
        return None
