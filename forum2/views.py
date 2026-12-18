from django.contrib.auth import authenticate
from django.http import HttpResponse, HttpResponseRedirect
from django.shortcuts import render
from django.utils.http import url_has_allowed_host_and_scheme
from django.utils.safestring import mark_safe
from iommi import (
    Form,
    Field,
    Page,
    html,
)

from forum.views import subscriptions


def error_test(request):
    asd()


def blank(request):
    return HttpResponse('')


def logout(request):
    from django.contrib.auth import logout
    logout(request)
    return HttpResponseRedirect('/login/')


def welcome(request):
    return render(request, template_name='forum/welcome.html')


def index(request):
    if request.user_agent.is_mobile:
        return subscriptions(request, template_name='forum/index_mobile.html')
    return render(request, template_name='forum/index.html')


def login(request):
    from django.contrib.auth import login

    def next_url():
        url = request.GET.get('next', '/')
        if not url_has_allowed_host_and_scheme(url, allowed_hosts={request.get_host()}):
            return '/'
        return url

    if request.user.is_authenticated:
        return HttpResponseRedirect(next_url())

    class LoginForm(Form):
        username = Field(input__attrs=dict(autocomplete='username', autocapitalize='none', autocorrect='off'))
        password = Field.password(input__attrs__autocomplete='current-password')

        class Meta:
            title = 'Login'
            actions__submit__display_name = 'Log in'

            @staticmethod
            def actions__submit__post_handler(form, **_):
                if not form.is_valid():
                    return

                user = authenticate(
                    request=request,
                    username=form.fields.username.value,
                    password=form.fields.password.value,
                )

                if user is None:
                    form.add_error('Unknown username or password')
                    return

                login(request, user)
                return HttpResponseRedirect(next_url())

    class LoginPage(Page):
        styling = html.style("""
        .extra_links, .form {
            margin-left: auto;
            margin-right: auto;
            max-width: 710px;
        }
        """)

        form = LoginForm()

        links = html.div(
            attrs__class__extra_links=True,
            attrs__style={'text-align': 'right'},
            children__create_account=html.a('Create account', attrs__href='/create-account/'),
            children__p=html.div(),
            children__forgot_passsword=html.a('Forgot your password?', attrs__href='/forgot-password/'),
        )

        set_focus = html.script(mark_safe('document.getElementById("id_username").focus();'))

    return LoginPage()


def test_n_plus_1(request):
    from forum.models import Message
    for message in Message.objects.all():
        message.room
    return HttpResponse('')
