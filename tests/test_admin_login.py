"""The admin's door: no password set means nobody gets in (MISTAKES.md
2026-12-09: the fallback password was written in a public repository)."""
import os

from werkzeug.security import generate_password_hash

import admin_setup_simple as admin
import app as A
from conftest import ROOT

OLD_FALLBACK = 'fight' + 'schedule' + '2025'      # in the repository's history for good


def _post(password):
    c = A.app.test_client()
    r = c.post('/admin/login', data={'password': password})
    with c.session_transaction() as s:
        return r, bool(s.get('admin_authenticated'))


def test_no_variable_means_no_hash():
    assert admin._admin_password_hash({}) is None
    assert admin._admin_password_hash({'ADMIN_PASSWORD': ''}) is None
    assert admin._admin_password_hash({'ADMIN_PASSWORD_HASH': 'pbkdf2:x'}) == 'pbkdf2:x'
    assert admin._admin_password_hash({'ADMIN_PASSWORD': 'a long one'}).startswith(('scrypt:', 'pbkdf2:'))


def test_with_no_password_set_the_login_is_closed_and_says_why(monkeypatch):
    monkeypatch.setattr(admin, 'ADMIN_PASSWORD_HASH', None)
    for attempt in (OLD_FALLBACK, ''):
        r, inside = _post(attempt)
        assert r.status_code == 200 and not inside
        assert b'No admin password is set on the server' in r.data


def test_with_a_password_set_only_that_password_opens_it(monkeypatch):
    monkeypatch.setattr(admin, 'ADMIN_PASSWORD_HASH', generate_password_hash('correct horse'))
    monkeypatch.setattr(admin.time, 'sleep', lambda s: None)
    r, inside = _post(OLD_FALLBACK)
    assert not inside and b'Wrong password' in r.data
    r, inside = _post('correct horse')
    assert r.status_code == 302 and inside


def test_the_old_fallback_is_written_nowhere_in_the_code():
    for name in os.listdir(ROOT):
        if name.endswith('.py'):
            with open(os.path.join(ROOT, name), encoding='utf-8') as f:
                assert OLD_FALLBACK not in f.read(), name
