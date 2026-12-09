"""The record in a Wikipedia infobox: one block per sport, each under its own heading.

The fixtures are the infobox tables of eight real articles as Wikipedia served
them on 2026-12-08, cut down to the table with pictures, links and styling
removed (tests/fixtures/wikipedia_infobox_2026-12-08/). Text from Wikipedia,
CC BY-SA 4.0. On that day the site showed Bahamondes as 35-0-1, Serrano as
2-0-1, Pettis as 3-14, McKean as 1-0 and Kowalkiewicz as 16-1.
"""
import os
from datetime import datetime, timedelta

import pytest

import profile_store
from scrapers import fighter_profiles as fp
from conftest import FIXTURES

_DIR = os.path.join(FIXTURES, 'wikipedia_infobox_2026-12-08')


def _record(name, sport):
    with open(os.path.join(_DIR, name + '.html'), encoding='utf-8') as f:
        return fp.parse_profile(f.read(), name, sport)['record']


@pytest.mark.parametrize('name, sport, expected', [
    # MMA first, an amateur kickboxing block after it
    ('ignacio_bahamondes', 'UFC', {'total': 25, 'wins': 18, 'ko_wins': 11, 'sub_wins': 2, 'dec_wins': 5, 'losses': 7}),
    # boxing first (1-5-4), MMA after it
    ('charles_johnson', 'UFC', {'total': 29, 'wins': 20, 'ko_wins': 8, 'sub_wins': 4, 'dec_wins': 8, 'losses': 9}),
    # kickboxing first (12-1-1), MMA after it
    ('chidi_njokuani', 'UFC', {'total': 39, 'wins': 26, 'ko_wins': 15, 'sub_wins': 1, 'dec_wins': 10, 'losses': 12,
                               'no_contests': 1}),
    # an amateur block with a "Losses" row and no "Wins" row
    ('karolina_kowalkiewicz', 'UFC', {'total': 26, 'wins': 16, 'ko_wins': 1, 'sub_wins': 3, 'dec_wins': 12, 'losses': 10}),
    # "Boxing record [2]": the heading carries a footnote
    ('tyson_fury', 'Boxing', {'total': 39, 'wins': 36, 'ko_wins': 25, 'losses': 2, 'draws': 1}),
    # a boxer with an MMA block after the boxing one
    ('amanda_serrano', 'Boxing', {'total': 55, 'wins': 50, 'ko_wins': 32, 'losses': 4, 'draws': 1}),
    # boxing, kickboxing, MMA and amateur blocks
    ('demsey_mckean', 'Boxing', {'total': 27, 'wins': 25, 'ko_wins': 17, 'losses': 2}),
    # one article, two sports: each card gets the record of its own sport
    ('anthony_pettis', 'Boxing', {'total': 2, 'wins': 1, 'losses': 1}),
    ('anthony_pettis', 'UFC', {'total': 39, 'wins': 25, 'ko_wins': 11, 'sub_wins': 8, 'dec_wins': 6, 'losses': 14}),
])
def test_the_record_is_the_block_for_the_fighters_sport(name, sport, expected):
    assert _record(name, sport) == expected


def test_no_block_for_the_sport_means_no_record():
    # Njokuani has kickboxing and MMA blocks: on a boxing card neither is his boxing record
    assert _record('chidi_njokuani', 'Boxing') == {}
    # Fury has no MMA block
    assert _record('tyson_fury', 'UFC') == {}


def test_without_a_sport_the_first_professional_block_is_read():
    assert _record('ignacio_bahamondes', None)['wins'] == 18
    assert _record('amanda_serrano', None)['wins'] == 50
    assert _record('chidi_njokuani', None)['wins'] == 26     # kickboxing comes first and is skipped


def test_a_page_with_no_record_heading_keeps_its_rows():
    html = ('<table class="infobox"><tr><th>Height</th><td>6 ft 0 in (183 cm)</td></tr>'
            '<tr><th>Total fights</th><td>12</td></tr><tr><th>Wins</th><td>11</td></tr>'
            '<tr><th>Wins by KO</th><td>7</td></tr><tr><th>Losses</th><td>1</td></tr></table>')
    p = fp.parse_profile(html, 'X', 'Boxing')
    assert p['record'] == {'total': 12, 'wins': 11, 'ko_wins': 7, 'losses': 1} and p['height_cm'] == 183


def test_the_rest_of_the_tape_is_still_read():
    with open(os.path.join(_DIR, 'ignacio_bahamondes.html'), encoding='utf-8') as f:
        p = fp.parse_profile(f.read(), 'Ignacio Bahamondes', 'UFC')
    assert (p['height_cm'], p['reach_in'], p['reach_cm'], p['dob'], p['nickname']) == (191, 75.0, 191, '1997-08-27', 'La Jaula')
    assert p['has_tape'] and profile_store._tape({'profile': p})['record'] == '18-7'


def test_the_tape_shows_each_fighters_own_record():
    for name, sport, shown in (('amanda_serrano', 'Boxing', '50-4-1'), ('karolina_kowalkiewicz', 'UFC', '16-10'),
                               ('charles_johnson', 'UFC', '20-9'), ('demsey_mckean', 'Boxing', '25-2')):
        with open(os.path.join(_DIR, name + '.html'), encoding='utf-8') as f:
            p = fp.parse_profile(f.read(), name, sport)
        assert profile_store._tape({'profile': p})['record'] == shown


# ── stored profiles read by the old parser are fetched again ─────────────────

def test_profiles_from_an_older_parser_are_fetched_again():
    fresh = datetime.now().isoformat()
    fights = [{'fighter1': 'Ignacio Bahamondes', 'fighter2': 'Geoff Neal', 'date': '2026-12-12', 'sport': 'UFC'},
              {'fighter1': 'Joel Camilleri', 'fighter2': 'TBA', 'date': '2026-12-12', 'sport': 'UFC'}]
    current = {'resolver': profile_store.RESOLVER_VERSION, 'fetched_at': fresh}
    profiles = {
        'ignacio bahamondes': {**current, 'title': 'Ignacio Bahamondes'},                           # no stamp: old parser
        'geoff neal': {**current, 'title': 'Geoff Neal', 'parser': profile_store.PARSER_VERSION},   # current: keep
        'joel camilleri': {**current, 'title': None},                                               # no article: nothing to read again
    }
    assert [n for n, _ in profile_store._profile_work_list(fights, profiles)] == ['Ignacio Bahamondes']


def _run_job(monkeypatch, old, fetch):
    saved = {}
    monkeypatch.setattr(profile_store, 'load_profiles', lambda: dict(old))
    monkeypatch.setattr(profile_store, 'save_profiles', lambda d: saved.update(d))
    monkeypatch.setattr(profile_store._wiki, 'fetch_profile', fetch)
    monkeypatch.setattr(profile_store.time, 'sleep', lambda s: None)
    monkeypatch.setattr(profile_store._images, 'autofill_new_fighters', lambda: None)
    monkeypatch.setattr(profile_store.seo, 'sync_page_versions', lambda *a, **k: None)
    profile_store._profile_job_state['running'] = False
    profile_store._real_refresh_profiles(_CARD)
    return saved


_CARD = [{'fighter1': 'Ignacio Bahamondes', 'fighter2': 'TBA', 'date': '2026-12-12', 'sport': 'UFC'}]


def _stored_by_the_old_parser():
    return {'ignacio bahamondes': {'name': 'Ignacio Bahamondes', 'title': 'Ignacio Bahamondes', 'resolver': profile_store.RESOLVER_VERSION,
                                   'profile': {'record': {'wins': 35, 'losses': 0, 'draws': 1}},
                                   'fetched_at': (datetime.now() - timedelta(hours=1)).isoformat()}}


def test_a_profile_from_the_old_parser_is_read_again_once(monkeypatch):
    saved = _run_job(monkeypatch, _stored_by_the_old_parser(), lambda title, sport: {'record': {'wins': 18, 'losses': 7}})
    assert saved['ignacio bahamondes']['profile']['record'] == {'wins': 18, 'losses': 7}
    assert profile_store._profile_work_list(_CARD, saved) == []


def test_an_article_that_cannot_be_read_is_not_asked_for_on_every_run(monkeypatch):
    saved = _run_job(monkeypatch, _stored_by_the_old_parser(), lambda title, sport: None)
    assert saved['ignacio bahamondes']['profile']['record']['wins'] == 35     # what we had is kept
    assert profile_store._profile_work_list(_CARD, saved) == []               # and it waits for the weekly refresh


def test_a_refusal_leaves_the_profile_due(monkeypatch):
    def refuse(title, sport):
        raise fp.WikiUnavailable('HTTP 429')
    old = _stored_by_the_old_parser()
    saved = _run_job(monkeypatch, old, refuse)
    assert saved == old                                                       # nothing stamped
    assert [n for n, _ in profile_store._profile_work_list(_CARD, saved)] == ['Ignacio Bahamondes']
