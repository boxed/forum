from datetime import (
    datetime,
    timedelta,
)

import pytest
from django.contrib.auth.models import User
from django.test import Client

from authentication.backends import legacy_password_hash
from forum.models import (
    bytes_from_int,
    Message,
    Room,
)
from unread import (
    get_time,
    get_user_time,
    set_user_time,
)

pytestmark = [pytest.mark.django_db]


@pytest.fixture
def user():
    return User.objects.create_user(username='Möller', password='secret', email='foo@example.com')


@pytest.fixture
def client(user):
    client = Client()
    client.force_login(user)
    return client


@pytest.fixture
def room():
    return Room.objects.create(name='Flum')


def create_message(*, room, user, text, parent=None, time=datetime(2020, 1, 1), **kwargs):
    message = Message.objects.create(room=room, user=user, text=text, parent=parent, **kwargs)
    path = (bytes(parent.path) if parent else b'') + bytes_from_int(message.pk)
    # auto_now fields can only be set with update()
    Message.objects.filter(pk=message.pk).update(path=path, time_created=time, last_changed_time=time)
    if parent:
        Message.objects.filter(pk=parent.pk).update(has_replies=True)
    message.refresh_from_db()
    return message


def test_anonymous_is_redirected_to_login():
    response = Client().get('/rooms/')
    assert response.status_code == 302
    assert response['Location'] == '/login/?next=%2Frooms%2F'


def test_login(user):
    client = Client()
    assert client.get('/login/').status_code == 200

    response = client.post('/login/?next=/rooms/', data={'username': 'Möller', 'password': 'wrong', '-submit': ''})
    assert response.status_code == 200
    assert 'Unknown username or password' in response.content.decode()

    response = client.post('/login/?next=/rooms/', data={'username': 'Möller', 'password': 'secret', '-submit': ''})
    assert response.status_code == 302
    assert response['Location'] == '/rooms/'
    assert client.get('/rooms/').status_code == 200


def test_login_does_not_redirect_to_other_sites(user):
    response = Client().post('/login/?next=https://example.com/', data={'username': 'Möller', 'password': 'secret', '-submit': ''})
    assert response.status_code == 302
    assert response['Location'] == '/'


def test_login_with_legacy_password_upgrades_the_hash():
    user = User.objects.create(username='legacy', password=legacy_password_hash('räksmörgås'))
    client = Client()

    response = client.post('/login/', data={'username': 'legacy', 'password': 'wrong', '-submit': ''})
    assert response.status_code == 200
    assert 'Unknown username or password' in response.content.decode()

    response = client.post('/login/', data={'username': 'legacy', 'password': 'räksmörgås', '-submit': ''})
    assert response.status_code == 302

    user.refresh_from_db()
    assert '$' in user.password
    assert user.check_password('räksmörgås')


@pytest.mark.parametrize('username', ['möller', 'MÖLLER', 'moller', ' Möller '])
def test_login_finds_the_user_like_mysql_did(user, username):
    # The users come from MySQL, which compared usernames without regard to case, accents and trailing spaces
    client = Client()

    response = client.post('/login/', data={'username': username, 'password': 'wrong', '-submit': ''})
    assert 'Unknown username or password' in response.content.decode()

    response = client.post('/login/?next=/rooms/', data={'username': username, 'password': 'secret', '-submit': ''})
    assert response.status_code == 302
    assert response['Location'] == '/rooms/'
    assert client.get('/rooms/').wsgi_request.user == user


def test_login_with_an_ambiguous_username_finds_nobody(user):
    User.objects.create_user(username='moller', password='other')

    assert Client().post('/login/', data={'username': 'MOLLER', 'password': 'secret', '-submit': ''}).status_code == 200
    # the exact names still work
    assert Client().post('/login/', data={'username': 'Möller', 'password': 'secret', '-submit': ''}).status_code == 302
    assert Client().post('/login/', data={'username': 'moller', 'password': 'other', '-submit': ''}).status_code == 302


def test_login_with_legacy_password_ignores_case_of_the_username():
    User.objects.create(username='Legacy', password=legacy_password_hash('räksmörgås'))

    assert Client().post('/login/', data={'username': 'legacy', 'password': 'räksmörgås', '-submit': ''}).status_code == 302


def test_find_user_for_password_reset(user):
    from authentication.backends import find_user

    assert find_user('möller') == user
    assert find_user('nobody') is None
    assert find_user('') is None
    assert find_user(None) is None


def test_wiki_urls_ignore_case(client):
    from wiki.models import Context, Document, DocumentVersion

    context = Context.objects.create(name='Hemsidor')
    document = Document.objects.create(context=context, name='StartSida')
    DocumentVersion.objects.create(document=document, name='StartSida', version=1, content='hello wiki')

    assert 'StartSida' in client.get('/wiki/Hemsidor/').content.decode()
    assert 'StartSida' in client.get('/wiki/hemsidor/').content.decode()
    assert client.get('/wiki/Hemsidor/StartSida/versions/').status_code == 200
    assert client.get('/wiki/hemsidor/startsida/versions/').status_code == 200
    assert client.get('/wiki/hemsidor/missing/versions/').status_code == 404
    assert client.get('/wiki/missing/').status_code == 404


def test_main_pages_render(client, room):
    for url in ['/', '/welcome/', '/subscriptions/', '/rooms/', room.get_absolute_url(), '/wiki/', '/issues/', f'/subscribe/?identifier=forum/room:{room.pk}']:
        assert client.get(url).status_code == 200, url


def test_room_shows_messages_in_thread_order(client, user, room):
    other_room = Room.objects.create(name='Other')
    a = create_message(room=room, user=user, text='thread a')
    b = create_message(room=room, user=user, text='thread b')
    a1 = create_message(room=room, user=user, text='reply a1', parent=a)
    create_message(room=room, user=user, text='reply a1a', parent=a1)
    create_message(room=room, user=user, text='deleted message', visible=False)
    create_message(room=other_room, user=user, text='in another room')

    content = client.get(room.get_absolute_url()).content.decode()

    positions = [content.index(x) for x in ['thread a', 'reply a1', 'reply a1a', 'thread b']]
    assert positions == sorted(positions)
    assert 'deleted message' not in content
    assert 'in another room' not in content
    assert '2020-01-01 00:00:00' in content

    # indent is 3rem per level, plus 3
    assert content.count('border-left: 3rem') == 6
    assert content.count('border-left: 6rem') == 3
    assert content.count('border-left: 9rem') == 3

    content = client.get(room.get_absolute_url() + '?show_hidden=1').content.decode()
    assert 'deleted message' in content
    assert 'Hide deleted' in content


def test_room_starts_at_the_first_unread_page(client, user, room):
    for i in range(35):
        create_message(room=room, user=user, text=f'message-{i:02}.', time=datetime(2020, 1, 1) + timedelta(days=i))

    def shown(response):
        content = response.content.decode()
        return [i for i in range(35) if f'message-{i:02}.' in content]

    # Never visited: everything is unread, so start at the beginning
    assert shown(client.get(room.get_absolute_url())) == list(range(0, 10))

    # Everything is now read: start at the end. The last page absorbs the short tail.
    assert shown(client.get(room.get_absolute_url())) == list(range(20, 35))

    # Unread from message 14: start at the page containing it, and mark the first unread
    set_user_time(user=user, identifier=f'forum/room:{room.pk}', time=datetime(2020, 1, 15))
    response = client.get(room.get_absolute_url())
    assert shown(response) == list(range(10, 20))
    content = response.content.decode()
    assert content.count('id="first_new"') == 1
    assert content.index('id="first_new"') < content.index('message-14.')
    assert content.index('message-13.') < content.index('id="first_new"')

    assert shown(client.get(room.get_absolute_url() + '?page=1')) == list(range(0, 10))
    assert shown(client.get(room.get_absolute_url() + '?page=2')) == list(range(10, 20))
    assert shown(client.get(room.get_absolute_url() + '?page=3')) == list(range(20, 35))
    assert shown(client.get(room.get_absolute_url() + '?page=4')) == list(range(20, 35))


def test_room_start_page_ignores_deleted_messages(client, user, room):
    # Deleted messages aren't shown, so they must not count when finding the page of the first unread message
    for i in range(15):
        create_message(room=room, user=user, text=f'deleted-{i:02}.', time=datetime(2020, 1, 1), visible=False)
    for i in range(25):
        create_message(room=room, user=user, text=f'message-{i:02}.', time=datetime(2020, 1, 1) + timedelta(days=i))
    create_message(room=room, user=user, text='deleted and unread', time=datetime(2021, 1, 1), visible=False)

    set_user_time(user=user, identifier=f'forum/room:{room.pk}', time=datetime(2020, 1, 6))
    content = client.get(room.get_absolute_url()).content.decode()

    assert [i for i in range(25) if f'message-{i:02}.' in content] == list(range(0, 10))
    assert content.index('message-04.') < content.index('id="first_new"') < content.index('message-05.')

    # With deleted messages shown, they do count
    set_user_time(user=user, identifier=f'forum/room:{room.pk}', time=datetime(2020, 1, 6))
    content = client.get(room.get_absolute_url() + '?show_hidden=1').content.decode()
    assert [i for i in range(25) if f'message-{i:02}.' in content] == list(range(5, 15))
    assert content.index('id="first_new"') < content.index('message-05.')


def test_write_message_and_reply(client, user, room):
    response = client.get(f'{room.get_absolute_url()}write/?time=2020-01-01T00:00:00')
    assert response.status_code == 200

    response = client.post(
        f'{room.get_absolute_url()}write/?time=2020-01-01T00:00:00',
        data={'text': 'first!', 'room': room.pk, 'user': user.pk, '-submit': ''},
        headers={'referer': f'http://testserver{room.get_absolute_url()}?page=1'},
    )
    assert response.status_code == 302, response.content.decode()
    assert response['Location'] == f'{room.get_absolute_url()}?page=1&time=2020-01-01T00%3A00%3A00#first_new'

    message = Message.objects.get()
    assert message.text == 'first!'
    assert message.user == user
    assert bytes(message.path) == bytes_from_int(message.pk)
    assert not message.has_replies
    assert get_time(identifier=f'forum/room:{room.pk}') == message.last_changed_time

    response = client.post(
        f'{room.get_absolute_url()}write/?time=2020-01-01T00:00:00&parent={message.pk}',
        data={'text': 'reply', 'room': room.pk, 'user': user.pk, 'parent': message.pk, '-submit': ''},
        headers={'referer': f'http://testserver{room.get_absolute_url()}'},
    )
    assert response.status_code == 302, response.content.decode()

    reply = Message.objects.get(parent=message)
    assert bytes(reply.path) == bytes_from_int(message.pk) + bytes_from_int(reply.pk)
    assert reply.indent == 1
    message.refresh_from_db()
    assert message.has_replies
    assert get_time(identifier=f'forum/room:{room.pk}') == reply.last_changed_time


def test_edit_message(client, user, room):
    message = create_message(room=room, user=user, text='before')

    url = f'{message.get_absolute_url()}edit/?time=2020-01-01T00:00:00'
    assert 'before' in client.get(url).content.decode()

    response = client.post(
        url,
        data={'text': 'after', 'room': room.pk, 'user': user.pk, '-submit': ''},
        headers={'referer': f'http://testserver{room.get_absolute_url()}'},
    )
    assert response.status_code == 302, response.content.decode()

    message.refresh_from_db()
    assert message.text == 'after'
    assert message.last_changed_time > datetime(2020, 1, 1)


def test_delete_message(client, user, room):
    message = create_message(room=room, user=user, text='oops')

    url = f'{message.get_absolute_url()}delete/'
    response = client.get(url)
    assert response.status_code == 200
    assert 'oops' in response.content.decode()

    response = client.post(url)
    assert response.status_code == 302

    message.refresh_from_db()
    assert not message.visible
    assert message.last_changed_by == user


def test_visiting_a_room_marks_it_read(client, user, room):
    create_message(room=room, user=user, text='hello')
    before = datetime.now()
    client.get(room.get_absolute_url())
    assert get_user_time(user=user, identifier=f'forum/room:{room.pk}') >= before
