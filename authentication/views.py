from secrets import token_hex

from django.conf import settings
from django.contrib.auth import login
from django.contrib.auth.models import User
from django.core.mail import send_mail
from django.http import HttpResponseRedirect
from django.urls import reverse
from iommi import Form, Field

from .backends import find_user
from .models import ResetCode


def forgot_password(request):
    def parse(string_value, **_):
        user = find_user(string_value)
        if user is not None:
            return user
        # Several accounts can share an email address: then the username is needed
        users = list(User.objects.filter(email__iexact=string_value.strip())[:2])
        return users[0] if len(users) == 1 else None

    class ForgotPasswordForm(Form):
        username_or_email = Field(input__attrs=dict(autocomplete='username', autocapitalize='none', autocorrect='off'), is_valid=lambda parsed_data, **_: (parsed_data is not None, 'Unknown username or email'), parse=parse)

        class Meta:
            title = 'Request password reset'
            actions__submit__display_name = 'Send reset email'

            def actions__submit__post_handler(form, **_):
                if not form.is_valid():
                    return
                user = form.fields.username_or_email.value
                code = token_hex(64)
                ResetCode.objects.filter(user=user).delete()
                ResetCode.objects.create(user=user, code=code)

                send_mail(
                    subject=f'{settings.INSTALLATION_NAME} password reset',
                    message=f"Your reset code is: \n{code}",
                    from_email=settings.NO_REPLY_EMAIL,
                    recipient_list=[user.email],
                )
                return HttpResponseRedirect(reverse(reset_password))

    return ForgotPasswordForm()


def reset_password(request):
    def parse(string_value, **_):
        try:
            return ResetCode.objects.get(code=string_value)
        except User.DoesNotExist:
            return None

    class ResetPasswordForm(Form):
        reset_code = Field(is_valid=lambda parsed_data, **_: (parsed_data is not None, 'Invalid reset password code'), parse=parse)
        new_password = Field.password(input__attrs__autocomplete='new-password')
        confirm_password = Field.password(input__attrs__autocomplete='new-password', is_valid=lambda parsed_data, **_: (parsed_data == request.POST.get('new_password'), 'Passwords do not match'))

        class Meta:
            title = 'Reset password'

            def actions__submit__post_handler(form, **_):
                if form.is_valid():
                    reset_code = form.fields.reset_code.value
                    reset_code.user.set_password(form.fields.new_password.value)
                    login(request, reset_code.user)
                    reset_code.delete()
                    return HttpResponseRedirect('/')

    return ResetPasswordForm()
