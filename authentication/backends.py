import unicodedata
from base64 import b64encode
from hashlib import sha1

from django.contrib.auth.backends import ModelBackend
from django.contrib.auth.models import User
from django.utils.crypto import constant_time_compare


def legacy_password_hash(password):
    return b64encode(sha1(password.encode()).digest()).decode()


def fold(s):
    """
    Lowercase, without accents and surrounding whitespace: the way the old MySQL database compared text.
    """
    return ''.join(c for c in unicodedata.normalize('NFKD', s.strip().casefold()) if not unicodedata.combining(c))


def find_user(username):
    """
    The users were created in MySQL, where "möller" and "moller" both found "Möller". Postgres compares text
    exactly, so the forgiving comparison is done here. An ambiguous name finds nobody.
    """
    if not username:
        return None

    try:
        return User.objects.get(username=username)
    except User.DoesNotExist:
        pass

    folded = fold(username)
    pks = [pk for pk, name in User.objects.values_list('pk', 'username') if fold(name) == folded]
    if len(pks) != 1:
        return None
    return User.objects.get(pk=pks[0])


class ForgivingUsernameBackend(ModelBackend):
    """
    Django's own password check, after finding the user without regard to case and accents.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        user = find_user(username)
        return super().authenticate(request, username=user.username if user else username, password=password, **kwargs)


class LegacyPasswordBackend(ModelBackend):
    """
    Users imported from the old SKForum have their password stored as base64(sha1(password)), which Django's
    hashers can't identify. Accept those, and upgrade to a real hash on the first successful login.
    """

    def authenticate(self, request, username=None, password=None, **kwargs):
        if username is None or password is None:
            return None

        user = find_user(username)
        if user is None:
            return None

        if '$' in user.password or not self.user_can_authenticate(user):
            return None

        if not constant_time_compare(legacy_password_hash(password), user.password):
            return None

        user.set_password(password)
        user.save(update_fields=['password'])
        return user
