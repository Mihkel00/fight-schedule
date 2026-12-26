"""The two regional cards of January 2027: a Danish channel on a card the source lists, and a Polish card it does not."""
import json
import os
from datetime import datetime

import pytest
import time_machine

import app as A
import fight_store
import runs
import schedule_report
from conftest import FIXTURES

REAL_CHANNELS = fight_store.EXTRA_CHANNELS_FILE

HALL = 'Forum Horsens, Horsens, Denmark'
HORSENS = [{'fighter1': a, 'fighter2': b, 'date': '2027-01-23', 'time': '18:00', 'time_estimated': False, 'venue': HALL,
            'location': HALL, 'sport': 'Boxing', 'is_main_event': i == 0, 'streaming': 'DAZN', 'rounds': None,
            'weight_class': 'Title Super Middleweight' if i == 0 else ''}
           for i, (a, b) in enumerate([('Janibek Alimkhanuly', 'Jacob Bank'), ('Thorbjorn Boudigaard', 'Jordan Thompson')])]
OTHER = dict(HORSENS[0], fighter1='Daniel Dubois', fighter2='Joseph Parker', date='2027-01-30',
             venue='Co-op Live, Manchester, England', location='Co-op Live, Manchester, England')


@pytest.fixture(autouse=True)
def _files_of_that_day(monkeypatch):
    monkeypatch.setattr(fight_store, 'KEPT_CARDS_FILE', os.path.join(FIXTURES, 'kept_cards_2026-12-26.json'))
    monkeypatch.setattr(fight_store, 'EXTRA_CHANNELS_FILE', os.path.join(FIXTURES, 'extra_channels_2026-12-26.json'))


@pytest.fixture
def client(data_dir):
    with time_machine.travel('2026-12-26T12:00:00Z', tick=True):
        runs.write_json_atomic(A.CACHE_FILE, {'timestamp': datetime.now().isoformat(),
                                              'fights': [dict(f) for f in HORSENS] + [dict(OTHER)]})
        yield A.app.test_client()


def test_the_danish_channel_is_on_that_card_only(client):
    html = client.get('/boxing-event/janibek-alimkhanuly-vs-jacob-bank-2027-01-23').get_data(as_text=True)
    assert html.index('Watch on DAZN') < html.index('Most other countries') < html.index('Watch on DirekteSport') < html.index('<small>Denmark')
    r = client.get('/go/direktesport?event=x')
    assert r.status_code == 302 and r.headers['Location'].startswith('https://direktesport.dk/')
    other = client.get('/boxing-event/daniel-dubois-vs-joseph-parker-2027-01-30').get_data(as_text=True)
    assert 'Watch on DAZN' in other and 'DirekteSport' not in other and 'Most other countries' not in other


def test_every_extra_channel_entry_is_whole():
    entries = json.load(open(REAL_CHANNELS, encoding='utf-8'))
    for e in entries:
        assert all(e.get(k) for k in ('card', 'sport', 'date', 'venue', 'channels', 'checked', 'evidence'))
        assert all(c.get('name') and c.get('note') for c in e['channels'])
    assert fight_store.extra_channels(dict(HORSENS[0], date='2027-01-24')) is None      # moved: checked again by hand


def test_the_polish_card_is_shown_without_a_time(client):
    from urllib.parse import quote
    assert 'Puczyński' in client.get('/boxing').get_data(as_text=True)
    path = '/boxing-event/łukasz-puczynski-vs-krzysztof-twardowski-2027-01-29'
    r = client.get(quote(path))
    html = r.get_data(as_text=True)
    assert r.status_code == 200 and 'Polish cruiserweight title' in html and 'Time TBA' in html
    assert 'Polsat Sport / Polsat Box Go' in html
    assert 'content="index' in html
    assert 'puczynski' in client.get('/sitemap.xml').get_data(as_text=True)
    assert client.get('/calendar/boxing.ics').status_code == 200


def test_the_source_spelling_it_without_accents_takes_over(client):
    listed = dict(HORSENS[0], fighter1='Lukasz Puczynski', fighter2='Krzysztof Twardowski', date='2027-01-29', venue='Zukowo, Poland')
    out = fight_store.apply_kept_cards([listed])
    assert out == [listed]
    states = schedule_report._kept_states(out, fight_store.load_kept_cards(), '2026-12-26')
    assert next(s for s in states if 'Puczy' in s['card'])['state'] == 'source lists it again'
