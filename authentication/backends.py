from base64 import b64encode
from hashlib import sha1

from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import User
from django.utils.crypto import constant_time_compare


def legacy_password_hash(password):
    return b64encode(sha1(password.encode()).digest()).decode()


class LegacyPasswordBackend(ModelBackend):
    """
    Users imported from the old SKForum have their password stored as base64(sha1(password)), which Django's
    hashers can't identify. Accept those, and upgrade to a real hash on the first successful login.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None

        try:
            user = User.objects.get(username=username)
        except User.DoesNotExist:
            return None

        if '$' in user.password or not self.user_can_authenticate(user):
            return None

        if not constant_time_compare(legacy_password_hash(password), user.password):
            return None

        user.set_password(password)
        user.save(update_fields=['password'])
        return user
