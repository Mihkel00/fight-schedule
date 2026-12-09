"""The admin's time override: what is typed is checked, an override is a
checked time, and an override that matches no fight says so
(MISTAKES.md 2026-12-09)."""
import datetime
import json
import os
import re

import pytest

import app as A
import fight_store
from conftest import read_fixture
from scrapers import boxing_scraper as B

LOPEZ = 'Luis Alberto Lopez vs Angel Garcia|2026-12-13'       # the source's estimate, 00:00
BIVOL = 'Dmitry Bivol vs Callum Smith|2026-12-12'             # corrected by hand to 19:00


def _seed(data_dir, overrides):
    fights = B.parse(read_fixture('boxing_rsd_2026-12-09.html'))['fights']
    A._runs.write_json_atomic(A.CACHE_FILE, {'timestamp': datetime.datetime.now().isoformat(), 'fights': fights})
    with open(os.path.join(data_dir, 'time_overrides.json'), 'w') as f:
        json.dump(overrides, f)


def _stored(key):
    return next(f for f in fight_store.load_cache() if fight_store.get_fight_key(f) == key)


def _admin():
    c = A.app.test_client()
    with c.session_transaction() as s:
        s['admin_authenticated'] = True
    return c


def _file(data_dir):
    with open(os.path.join(data_dir, 'time_overrides.json')) as f:
        return json.load(f)


@pytest.mark.parametrize('typed,stored', [('19:00', '19:00'), ('9:05', '09:05'), (' 00:00 ', '00:00'), ('23:59', '23:59')])
def test_a_24_hour_time_is_kept_as_the_site_stores_one(typed, stored):
    assert fight_store.clean_override_time(typed) == stored


@pytest.mark.parametrize('typed', ['9:00 PM ET', '9pm', '24:00', '19:60', '1900', '19.00', '', None, '19:00 UTC'])
def test_anything_else_is_not_a_time(typed):
    assert fight_store.clean_override_time(typed) is None


def test_an_override_is_a_checked_time_not_an_estimate(data_dir):
    _seed(data_dir, {LOPEZ: '23:30'})
    f = _stored(LOPEZ)
    assert (f['date'], f['time'], f['time_estimated']) == ('2026-12-13', '23:30', False)
    page = A.app.test_client().get('/boxing-event/luis-alberto-lopez-vs-angel-garcia-2026-12-13').get_data(as_text=True)
    assert 'data-utc-time="23:30" data-date="2026-12-13" data-estimated="false"' in page
    assert 'Estimated' not in page


def test_an_override_wins_over_a_correction(data_dir):
    _seed(data_dir, {BIVOL: '14:00'})
    f = _stored(BIVOL)
    assert (f['time'], f['time_estimated'], f['source_start']) == ('14:00', False, '2026-12-12 TBA')


def test_the_time_the_old_form_asked_for_is_left_out(data_dir):
    _seed(data_dir, {LOPEZ: '9:00 PM ET'})
    f = _stored(LOPEZ)
    assert (f['time'], f['time_estimated']) == ('00:00', True)                 # as the source has it
    c = A.app.test_client()
    assert 'PM ET' not in c.get('/boxing-event/luis-alberto-lopez-vs-angel-garcia-2026-12-13').get_data(as_text=True)
    feed = c.get('/calendar/boxing.ics').get_data(as_text=True)
    starts = re.findall(r'^DTSTART[^\r\n]*', feed, re.M)
    assert starts and all(re.fullmatch(r'DTSTART:\d{8}T\d{6}Z|DTSTART;VALUE=DATE:\d{8}', s) for s in starts)


def test_the_form_asks_for_what_the_site_reads(data_dir):
    _seed(data_dir, {})
    form = _admin().get('/admin/time_overrides/add').get_data(as_text=True)
    assert 'PM ET' not in form and 'as you want it displayed' not in form
    assert 'UTC' in form and 'placeholder="19:00"' in form
    example = re.search(r'for example (\d{2}:\d{2})', form).group(1)
    assert fight_store.clean_override_time(example) == example                  # the hint's own example is accepted


def test_a_time_the_site_cannot_read_is_refused_and_what_was_typed_is_kept(data_dir):
    _seed(data_dir, {})
    r = _admin().post('/admin/time_overrides/add', data={'matchup': 'Dmitry Bivol vs Callum Smith', 'date': '2026-12-12', 'time': '9:00 PM ET'})
    page = r.get_data(as_text=True)
    assert r.status_code == 200 and 'is not a time the site can read' in page
    assert 'value="Dmitry Bivol vs Callum Smith"' in page and 'value="9:00 PM ET"' in page
    assert _file(data_dir) == {}


def test_a_good_override_is_saved_and_said_to_apply(data_dir):
    _seed(data_dir, {})
    c = _admin()
    r = c.post('/admin/time_overrides/add', data={'matchup': ' Dmitry Bivol  vs Callum Smith ', 'date': '2026-12-12', 'time': '9:30'},
               follow_redirects=True)
    page = r.get_data(as_text=True)
    assert _file(data_dir) == {BIVOL: '09:30'}
    assert 'is now 09:30 UTC' in page and '>Applies<' in page
    assert _stored(BIVOL)['time'] == '09:30'


def test_an_override_no_fight_matches_says_so_and_names_the_nearest(data_dir):
    _seed(data_dir, {})
    c = _admin()
    r = c.post('/admin/time_overrides/add', data={'matchup': 'Dmitry Bivol vs Calum Smith', 'date': '2026-12-12', 'time': '19:00'},
               follow_redirects=True)
    page = r.get_data(as_text=True)
    assert 'it does nothing yet' in page and 'Dmitry Bivol vs Callum Smith on 2026-12-12' in page
    assert 'No fight matches' in page
    # the right name on the wrong day does nothing either, and the list keeps saying so
    _seed(data_dir, {'Dmitry Bivol vs Callum Smith|2026-12-13': '19:00', LOPEZ: '9pm'})
    page = c.get('/admin/time_overrides/').get_data(as_text=True)
    assert page.count('No fight matches') == 1 and 'Not a 24-hour time' in page


def test_saving_the_same_fight_twice_keeps_one_override(data_dir):
    _seed(data_dir, {})
    c = _admin()
    for t in ('18:00', '19:00'):
        c.post('/admin/time_overrides/add', data={'matchup': 'Dmitry Bivol vs Callum Smith', 'date': '2026-12-12', 'time': t})
    assert _file(data_dir) == {BIVOL: '19:00'}


def test_the_admin_pages_need_a_sign_in(data_dir):
    _seed(data_dir, {})
    c = A.app.test_client()
    r = c.post('/admin/time_overrides/add', data={'matchup': 'Dmitry Bivol vs Callum Smith', 'date': '2026-12-12', 'time': '19:00'})
    assert r.status_code in (302, 403) and _file(data_dir) == {}
