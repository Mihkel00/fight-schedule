"""Cards kept by hand: a card that is on and that the source has stopped
listing stays on the site (MISTAKES.md 2026-12-09). The page is production's
own: boxingschedule.co later on 9 December 2026, after it grew from 59 fights
to 171 and dropped Bivol v Smith, three days before the fight."""
import datetime
import json
import os

import pytest

import app as A
import fight_store
import pipeline
from conftest import FIXTURES, ROOT, read_fixture
from scrapers import boxing_scraper as B

EARLIER = 'boxing_rsd_2026-12-09.html'
LATER = 'boxing_rsd_2026-12-09_later.html'
BIVOL = '/boxing-event/dmitry-bivol-vs-callum-smith-2026-12-12'
CARD = {('Dmitry Bivol', 'Callum Smith'), ('Albert Ramirez', 'Sharabutdin Ataev'),
        ('Bakhram Murtazaliev', 'Johan Gonzalez'), ('Vadim Tukov', 'Lucas Bastida'),
        ('Denis Savitsky', 'Keivan Safari')}


LIST = os.path.join(FIXTURES, 'kept_cards_2026-12-09.json')   # the list as shipped that day


@pytest.fixture(autouse=True)
def _the_list_of_9_december(monkeypatch):
    monkeypatch.setattr(fight_store, 'KEPT_CARDS_FILE', LIST)


def _page(name):
    return B.parse(read_fixture(name))['fights']


def _names(fights):
    return {(f['fighter1'], f['fighter2']) for f in fights}


def _bivol_card(fights):
    return [f for f in fights if (f['fighter1'], f['fighter2']) in CARD]


def _stub(monkeypatch, boxing):
    monkeypatch.setattr(pipeline, 'scrape_boxing_events', lambda: {'fights': boxing, 'outcome': 'parsed', 'layout': 'test'})
    monkeypatch.setattr(pipeline, 'scrape_ufc_events', lambda: {'fights': [], 'outcome': 'parsed', 'layout': 'test'})
    monkeypatch.setitem(pipeline.FLOOR, 'UFC', 0)


def _write_cache(fights):
    A._runs.write_json_atomic(A.CACHE_FILE, {'timestamp': datetime.datetime.now().isoformat(), 'fights': fights})


# ------------------------------------------------------------ what the source did

def test_the_source_dropped_a_card_that_is_on():
    earlier, later = _page(EARLIER), _page(LATER)
    assert len(earlier) == 59 and len(later) == 171
    assert CARD <= _names(earlier)
    assert not CARD & _names(later)
    assert not any('Bivol' in f['fighter1'] + f['fighter2'] for f in later)


def test_the_same_page_moved_fury_v_joshua_and_the_correction_still_holds():
    fury = next(f for f in _page(LATER) if f['fighter1'] == 'Tyson Fury')
    assert (fury['date'], fury['time'], fury['time_estimated']) == ('2026-12-11', '17:30', True)
    fury = next(f for f in fight_store.apply_time_corrections(_page(LATER)) if f['fighter1'] == 'Tyson Fury')
    assert (fury['time'], fury['time_estimated'], fury['source_start']) == ('23:00', False, '2026-12-11 17:30')


# ------------------------------------------------------------------ the list

def _check_shape(cards):
    for c in cards:
        assert c['sport'] in ('Boxing', 'UFC') and c['card']
        assert len(c['evidence']) > 80
        datetime.date.fromisoformat(c['checked'])
        datetime.date.fromisoformat(c['date'])
        assert fight_store.clean_override_time(c['time']) == c['time'] or c['time'] == 'TBA'
        assert c['venue'] and c['location']
        assert c['fights'] and sum(1 for b in c['fights'] if b.get('is_main_event')) == 1
        assert all(b['fighter1'] and b['fighter2'] for b in c['fights'])
        assert len({fight_store._pair(b) for b in c['fights']}) == len(c['fights'])


def test_every_kept_card_says_who_says_it_is_on():
    """The shipped list, whatever it holds today (it may be empty), and the copy these tests use."""
    with open(os.path.join(ROOT, 'kept_cards.json'), encoding='utf-8') as f:
        shipped = json.load(f)
    assert isinstance(shipped, list)
    _check_shape(shipped)
    cards = fight_store.load_kept_cards()
    assert [c['card'] for c in cards] == ['Dmitry Bivol vs Callum Smith']
    _check_shape(cards)


def test_a_kept_fight_has_every_field_a_scraped_one_has():
    scraped = _page(LATER)[0]
    for f in fight_store.kept_card_fights(fight_store.load_kept_cards()[0]):
        assert set(scraped) <= set(f), set(scraped) - set(f)
        assert f['kept'] is True and f['sport'] == 'Boxing'


def test_bivol_v_smith_is_kept_as_the_site_had_it():
    out = fight_store.apply_kept_cards(fight_store.apply_time_corrections(_page(LATER)))
    card = _bivol_card(out)
    assert len(out) == 171 + 5 and _names(card) == CARD
    assert all((f['date'], f['time'], f['time_estimated'], f['streaming']) == ('2026-12-12', '19:00', False, 'DAZN') for f in card)
    assert [f['fighter1'] for f in card if f['is_main_event']] == ['Dmitry Bivol']
    assert card[0]['fighter1'] == 'Dmitry Bivol'                          # the main event leads its card
    assert [f['date'] for f in out] == sorted(f['date'] for f in out)     # and the schedule is still in date order
    main = card[0]
    assert (main['rounds'], main['weight_class'], main['venue']) == ('12', 'Title Light Heavyweight', 'Ekaterinburg, Russia')


def test_the_source_wins_while_it_lists_the_card():
    before = fight_store.apply_time_corrections(_page(EARLIER))
    out = fight_store.apply_kept_cards([dict(f) for f in before])
    assert len(out) == 59 and not any(f.get('kept') for f in out)
    assert next(f for f in out if f['fighter1'] == 'Dmitry Bivol')['venue'] == 'Ekatirinburg, Russia'   # the source's own


def test_one_bout_back_at_the_source_on_any_date_and_the_whole_entry_stands_down():
    relisted = {'sport': 'Boxing', 'fighter1': 'Callum Smith', 'fighter2': 'DMITRY BIVOL', 'date': '2027-02-20',
                'time': 'TBA', 'time_estimated': False, 'venue': 'Riyadh, Saudi Arabia'}
    out = fight_store.apply_kept_cards(_page(LATER) + [relisted])
    assert len(out) == 172 and not any(f.get('kept') for f in out)
    ufc = dict(relisted, sport='UFC')                                    # another sport's pair is not this card
    assert len(_bivol_card(fight_store.apply_kept_cards(_page(LATER) + [ufc]))) == 5


def test_applying_twice_adds_nothing_and_keeps_the_pictures():
    once = fight_store.apply_kept_cards(_page(LATER))
    next(f for f in once if f['fighter1'] == 'Dmitry Bivol')['fighter1_image'] = '/persisted-fighters/dmitry-bivol.jpg?v=1'
    twice = fight_store.apply_kept_cards(once)
    assert len(twice) == len(once) == 176
    assert next(f for f in twice if f['fighter1'] == 'Dmitry Bivol')['fighter1_image'].endswith('dmitry-bivol.jpg?v=1')


def test_a_kept_fight_follows_the_file():
    cards = json.loads(json.dumps(fight_store.load_kept_cards()))
    held = fight_store.apply_kept_cards(_page(LATER), cards)
    cards[0]['time'] = '19:30'
    moved = fight_store.apply_kept_cards(held, cards)
    assert len(moved) == 176 and all(f['time'] == '19:30' for f in _bivol_card(moved))
    gone = fight_store.apply_kept_cards(moved, [])                       # the entry is taken out: the card is off
    assert len(gone) == 171 and not _bivol_card(gone)


def test_a_card_long_over_is_not_put_back():
    cards = json.loads(json.dumps(fight_store.load_kept_cards()))
    cards[0]['date'] = '2026-06-01'                                      # months before the fixtures' day
    assert len(fight_store.apply_kept_cards(_page(LATER), cards)) == 171


def test_no_list_changes_nothing(monkeypatch):
    monkeypatch.setattr(fight_store, 'KEPT_CARDS_FILE', os.path.join(FIXTURES, 'no-kept-cards.json'))
    fights = _page(LATER)
    assert fight_store.apply_kept_cards(fights) is fights


# ------------------------------------------------------ through the site itself

def test_a_scrape_of_the_later_page_still_has_the_card(data_dir, monkeypatch):
    _stub(monkeypatch, _page(LATER))
    out = A._scrape_all_sources()
    assert _names(_bivol_card(out)) == CARD
    assert len(out) == len({fight_store._fight_key(f) for f in out})    # nothing listed twice
    stored = fight_store.load_cache()
    assert len(_bivol_card(stored)) == 5 and len(stored) == len(out)
    # the scraper's own record is the scraper's: 171, with no kept fight in its last good run
    assert len(fight_store.load_last_good('Boxing')) == 171
    assert not _bivol_card(fight_store.load_last_good('Boxing'))
    A._scrape_all_sources()                                             # and the next scrape does not double it
    assert len(_bivol_card(fight_store.load_cache())) == 5


def test_a_cache_written_after_the_card_was_dropped_gets_it_back_on_load(data_dir):
    """The deploy does not wait for the next scrape."""
    _write_cache(_page(LATER))
    for _ in range(2):
        fights = fight_store.load_cache()
        assert len(_bivol_card(fights)) == 5 and len(fights) == 176


def test_the_cards_page_answers_and_shows_the_checked_time(data_dir):
    _write_cache(_page(LATER))
    c = A.app.test_client()
    page = c.get(BIVOL)
    assert page.status_code == 200
    text = page.get_data(as_text=True)
    assert 'data-utc-time="19:00" data-date="2026-12-12" data-estimated="false"' in text
    assert 'Callum Smith' in text and 'Sharabutdin Ataev' in text and 'Keivan Safari' in text
    assert 'Ekaterinburg' in text and 'Ekatirinburg' not in text
    assert b'Bivol' in c.get('/boxing').data


def test_without_the_list_the_same_cache_has_no_such_page(data_dir, monkeypatch):
    monkeypatch.setattr(fight_store, 'KEPT_CARDS_FILE', os.path.join(FIXTURES, 'no-kept-cards.json'))
    _write_cache(_page(LATER))
    assert A.app.test_client().get(BIVOL).status_code == 404


def test_the_cancelled_cards_are_not_kept(data_dir):
    _write_cache(_page(LATER))
    c = A.app.test_client()
    assert c.get('/boxing-event/luis-alberto-lopez-vs-angel-garcia-2026-12-13').status_code == 404
    assert not any('Fortunato' in f['fighter2'] for f in fight_store.load_cache())
