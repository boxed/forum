from forum2.settings import *  # noqa: F401,F403
from forum2.settings import INSTALLED_APPS, TEMPLATES


class HighlightBrokenVariable:
    def __contains__(self, item):
        return True

    def __mod__(self, other):
        raise Exception(f'Tried to render non-existent variable {other}')


TEMPLATES[0]['OPTIONS']['string_if_invalid'] = HighlightBrokenVariable()

INSTALLED_APPS = INSTALLED_APPS + ['tests']

# Fast and insecure, for tests only
PASSWORD_HASHERS = ['django.contrib.auth.hashers.MD5PasswordHasher']
