"""A card the source drops in fight week is held until its day, and a fight
that is off is taken down by hand (MISTAKES.md 2026-12-09). The pages are
production's own, both of 9 December 2026: boxingschedule.co before and after
it dropped Bivol v Smith, three days out, with nothing kept by hand here."""
import datetime
import json
import os

import pytest
import time_machine

import app as A
import fight_store
import pipeline
import schedule_report as R
from conftest import ROOT, read_fixture
from scrapers import boxing_scraper as B

EARLIER = 'boxing_rsd_2026-12-09.html'
LATER = 'boxing_rsd_2026-12-09_later.html'
DAY = '2026-12-09'
BIVOL = '/boxing-event/dmitry-bivol-vs-callum-smith-2026-12-12'
CARD = {('Dmitry Bivol', 'Callum Smith'), ('Albert Ramirez', 'Sharabutdin Ataev'),
        ('Bakhram Murtazaliev', 'Johan Gonzalez'), ('Vadim Tukov', 'Lucas Bastida'),
        ('Denis Savitsky', 'Keivan Safari')}
GARNER = {'card': 'Ryan Garner vs James Dickens', 'sport': 'Boxing', 'status': 'postponed', 'date': '2027-01-09',
          'checked': '2026-12-09',
          'evidence': 'BBC Sport (30 Nov 2026): postponed after Garner suffered an injury; the promoter, Queensberry, '
                      'will give updates in due course. The source still listed it nine days later.',
          'fights': [{'fighter1': 'James “Jazza” Dickens', 'fighter2': 'Ryan Garner'}]}


@pytest.fixture(autouse=True)
def _the_day_it_happened():
    with time_machine.travel('2026-12-09T12:44:00Z', tick=True):
        yield


def _page(name):
    return fight_store.apply_time_corrections(B.parse(read_fixture(name))['fights'])


def _bivol_card():
    return [f for f in _page(EARLIER) if (f['fighter1'], f['fighter2']) in CARD]


def _held(fights):
    return [f for f in fights if f.get('held')]


def _names(fights):
    return {(f['fighter1'], f['fighter2']) for f in fights}


def _f(f1, f2, day, main=True, **more):
    return dict({'sport': 'Boxing', 'fighter1': f1, 'fighter2': f2, 'date': day, 'time': '19:00', 'time_estimated': True,
                 'venue': 'London, England', 'is_main_event': main}, **more)


def _removed(monkeypatch, tmp_path, entries):
    path = tmp_path / 'removed_fights.json'
    path.write_text(json.dumps(entries), encoding='utf-8')
    monkeypatch.setattr(fight_store, 'REMOVED_FIGHTS_FILE', str(path))


def _stub(monkeypatch, boxing):
    monkeypatch.setattr(pipeline, 'scrape_boxing_events', lambda: {'fights': boxing, 'outcome': 'parsed', 'layout': 'test'})
    monkeypatch.setattr(pipeline, 'scrape_ufc_events', lambda: {'fights': [], 'outcome': 'parsed', 'layout': 'test'})
    monkeypatch.setitem(pipeline.FLOOR, 'UFC', 0)


# ------------------------------------------------------- held: the real day

def test_the_card_the_source_dropped_three_days_out_is_held():
    out = fight_store.hold_dropped_cards(_page(LATER), _page(EARLIER), today=DAY)
    held = _held(out)
    assert _names(held) == CARD and len(out) == 171 + 5
    assert all((f['date'], f['time'], f['time_estimated'], f['held_since']) == ('2026-12-12', '19:00', False, DAY) for f in held)
    assert [f['fighter1'] for f in held if f['is_main_event']] == ['Dmitry Bivol']


def test_a_main_event_that_leaves_a_card_still_listed_is_not_held():
    """Lopez v Garcia withdrew and Kissimmee went on under a new main event; Cuervo v TBA got an opponent."""
    earlier = _page(EARLIER)
    assert {'Luis Alberto Lopez', 'Juan David Cuervo', 'Jokin Garcia'} <= {f['fighter1'] for f in earlier if f['is_main_event']}
    held = _held(fight_store.hold_dropped_cards(_page(LATER), earlier, today=DAY))
    assert not any(f['fighter1'] in ('Luis Alberto Lopez', 'Juan David Cuervo') for f in held)


def test_a_card_more_than_a_week_out_is_not_held():
    """Jokin Garcia v Douadi left ten days out. And on 4 December, Bivol v Smith was eight days out."""
    assert not any(f['fighter1'] == 'Jokin Garcia' for f in _held(fight_store.hold_dropped_cards(_page(LATER), _page(EARLIER), today=DAY)))
    assert not _held(fight_store.hold_dropped_cards(_page(LATER), _bivol_card(), today='2026-12-04'))
    assert len(_held(fight_store.hold_dropped_cards(_page(LATER), _bivol_card(), today='2026-12-05'))) == 5


def test_a_card_on_today_is_left_to_the_finished_fights():
    assert not _held(fight_store.hold_dropped_cards(_page(LATER), _bivol_card(), today='2026-12-12'))


def test_a_scrape_that_failed_holds_nothing():
    assert not _held(fight_store.hold_dropped_cards(_page(LATER), _page(EARLIER), today=DAY, sports_ok={'Boxing': False}))


def test_a_card_kept_by_hand_is_not_held_as_well():
    kept = [dict(f, kept=True) if (f['fighter1'], f['fighter2']) in CARD else f for f in _page(EARLIER)]
    assert not _held(fight_store.hold_dropped_cards(_page(LATER), kept, today=DAY))


# ---------------------------------------------------------- held: the rules

def test_a_main_event_whose_fighter_is_listed_elsewhere_is_not_held():
    later = _page(LATER) + [_f('Dmitry Bivol', 'David Benavidez', '2027-02-20')]
    assert not _held(fight_store.hold_dropped_cards(later, _page(EARLIER), today=DAY))


def test_undercard_bouts_alone_are_not_a_card():
    before = [_f('Ann Alpha', 'Bea Beta', '2026-12-12', main=False), _f('Cy Gamma', 'Di Delta', '2026-12-12', main=False)]
    assert not _held(fight_store.hold_dropped_cards([], before, today=DAY))


def test_a_night_the_source_renames_is_the_same_night():
    """A UFC main event falls out and the event takes the next fight's name: same venue, same day."""
    old = dict(sport='UFC', venue='UFC APEX', time='01:00', time_estimated=False)
    before = [dict(old, fighter1='Ann Alpha', fighter2='Bea Beta', date='2026-12-13', event_name='UFC Fight Night: Alpha vs. Beta', bout_order=0),
              dict(old, fighter1='Cy Gamma', fighter2='Di Delta', date='2026-12-13', event_name='UFC Fight Night: Alpha vs. Beta', bout_order=1)]
    after = [dict(old, fighter1='Cy Gamma', fighter2='Di Delta', date='2026-12-13', event_name='UFC Fight Night: Gamma vs. Delta', bout_order=0)]
    assert not _held(fight_store.hold_dropped_cards(after, before, today=DAY))
    assert len(_held(fight_store.hold_dropped_cards([], before, today=DAY))) == 2      # the whole night gone: held


def test_a_held_card_stays_held_and_goes_when_the_source_lists_it_again():
    first = fight_store.hold_dropped_cards(_page(LATER), _page(EARLIER), today=DAY)
    second = fight_store.hold_dropped_cards(_page(LATER), first, today='2026-12-10')
    assert _names(_held(second)) == CARD and {f['held_since'] for f in _held(second)} == {DAY}
    back = _page(LATER) + _bivol_card()                                                   # the source has it back
    third = fight_store.hold_dropped_cards(back, second, today='2026-12-10')
    assert not _held(third) and len(third) == 176


def test_a_held_card_with_its_main_event_taken_off_by_hand_keeps_the_rest():
    first = fight_store.hold_dropped_cards(_page(LATER), _page(EARLIER), today=DAY)
    without = [f for f in first if f['fighter1'] != 'Dmitry Bivol']
    assert len(_held(fight_store.hold_dropped_cards(_page(LATER), without, today='2026-12-10'))) == 4


# ----------------------------------------------------------------- removed

def test_every_removed_fight_says_who_says_it_is_off():
    """The shipped list, whatever it holds today (it may be empty), and the entry these tests use."""
    with open(os.path.join(ROOT, 'removed_fights.json'), encoding='utf-8') as f:
        shipped = json.load(f)
    assert isinstance(shipped, list)
    for e in shipped + [GARNER]:
        assert e['sport'] in ('Boxing', 'UFC') and e['card'] and len(e['evidence']) > 80
        assert e.get('status', 'cancelled') in fight_store.REMOVED_STATUSES
        datetime.date.fromisoformat(e['date'])
        datetime.date.fromisoformat(e['checked'])
        assert e['fights'] and all(b['fighter1'] and b['fighter2'] for b in e['fights'])


def test_a_removed_fight_is_gone_and_only_that_one():
    page = _page(EARLIER)
    garner = [f for f in page if f['fighter1'] == 'Ryan Garner']
    assert [(f['fighter2'], f['date']) for f in garner] == [('James “Jazza” Dickens', '2027-01-09')]
    out = fight_store.apply_removed_fights(page, [GARNER])
    assert len(out) == 58 and not any(f['fighter1'] == 'Ryan Garner' for f in out)
    assert _names(out) == _names(page) - {('Ryan Garner', 'James “Jazza” Dickens')}


def test_a_removal_is_for_one_day():
    """Put back on another date, the fight is a fight again."""
    page = _page(EARLIER)
    assert len(fight_store.apply_removed_fights(page, [dict(GARNER, date='2027-02-27')])) == 59
    assert len(fight_store.apply_removed_fights(page, [dict(GARNER, sport='UFC')])) == 59


def test_a_removal_finds_a_fight_whose_day_was_corrected():
    """Lara v Tszyu: the source's Saturday, shown as Sunday. Either date names it."""
    lara = {'card': 'Lara vs Tszyu', 'sport': 'Boxing', 'fights': [{'fighter1': 'Erislandy Lara', 'fighter2': 'Tim Tszyu'}]}
    for day in ('2026-12-12', '2026-12-13'):
        out = fight_store.apply_removed_fights(_page(EARLIER), [dict(lara, date=day)])
        assert len(out) == 58 and not any(f['fighter1'] == 'Erislandy Lara' for f in out)


def test_no_list_and_an_empty_list_change_nothing(monkeypatch, tmp_path):
    page = _page(EARLIER)
    assert fight_store.apply_removed_fights(page) is page                      # no file
    _removed(monkeypatch, tmp_path, [])
    assert fight_store.apply_removed_fights(page) is page
    (tmp_path / 'removed_fights.json').write_text('{not json', encoding='utf-8')
    assert fight_store.apply_removed_fights(page) is page                      # a broken file removes nothing


# ------------------------------------------------------------ in the report

def test_the_report_says_the_card_is_held_and_what_to_do_if_it_is_off():
    before = _page(EARLIER)
    after = fight_store.hold_dropped_cards(_page(LATER), before, today=DAY)
    r = R.build(before, after, today=DAY, kept=[], overrides={}, removed=[])
    bivol = next(x for x in r['left'] if x['fight'] == 'Dmitry Bivol v Callum Smith')
    assert (bivol['days_out'], bivol['held'], bivol['kept']) == (3, True, False)
    text = ' | '.join(x['text'] for x in r['look'])
    assert ('Dmitry Bivol v Callum Smith (2026-12-12, 3 days out): The source no longer lists its card. The card is held '
            'on the site until its day; if it is cancelled, add it to removed_fights.json.') in text
    assert [(x['card'], x['state'], x['bouts'], x['since']) for x in r['fixes'] if x['kind'] == 'held card'] == \
        [('Dmitry Bivol vs Callum Smith', 'held', 5, DAY)]
    again = R.build(after, fight_store.hold_dropped_cards(_page(LATER), after, today=DAY), today=DAY, kept=[], overrides={}, removed=[])
    assert not again['left'] and not any('Bivol' in x['text'] for x in again['look'])     # said once, not every scrape


def test_the_report_says_when_a_removal_no_longer_does_anything():
    page = _page(EARLIER)
    r = R.build(page, fight_store.apply_removed_fights(page, [GARNER]), today=DAY, kept=[], overrides={}, removed=[GARNER], listed_raw=page)
    assert [(x['card'], x['state']) for x in r['fixes'] if x['kind'] == 'removed fight'] == [('Ryan Garner vs James Dickens', 'postponed')]
    assert not any('Garner' in x['text'] for x in r['look'])
    never = dict(GARNER, status='removed')                                     # a listing that was never a fight: no page,
    later = _page(LATER)                                                       # so once the source drops it the entry is idle
    r = R.build(later, later, today=DAY, kept=[], overrides={}, removed=[never], listed_raw=later)
    assert ('Ryan Garner vs James Dickens (2027-01-09): the source no longer lists it, so the removal does nothing '
            'and can go.') in ' | '.join(x['text'] for x in r['look'])
    r = R.build(later, later, today=DAY, kept=[], overrides={}, removed=[GARNER], listed_raw=later)
    assert not any('can go' in x['text'] for x in r['look'])                   # postponed: the entry keeps its page
    r = R.build(later, later, today='2027-01-10', kept=[], overrides={}, removed=[GARNER], listed_raw=later)
    assert [x['state'] for x in r['fixes'] if x['kind'] == 'removed fight'] == ['over']


# ------------------------------------------------------ through the site itself

def test_scrape_by_scrape_the_card_is_held_shown_reported_and_then_taken_down(data_dir, monkeypatch, tmp_path):
    import alerts
    sent = []
    monkeypatch.setattr(alerts, 'send', lambda subject, body: sent.append(body) or True)
    c = A.app.test_client()
    _stub(monkeypatch, B.parse(read_fixture(EARLIER))['fights'])
    assert len(A._scrape_all_sources()) == 59 and c.get(BIVOL).status_code == 200

    _stub(monkeypatch, B.parse(read_fixture(LATER))['fights'])               # the source drops the card
    out = A._scrape_all_sources()
    assert _names(_held(out)) == CARD and len(out) == 171 + 5 + 2            # and two finished fights of 6 December
    assert len(out) == len({fight_store._fight_key(f) for f in out})
    assert len(fight_store.load_last_good('Boxing')) == 171                  # the scraper's record is the scraper's
    page = c.get(BIVOL)
    assert page.status_code == 200 and 'data-utc-time="19:00" data-date="2026-12-12"' in page.get_data(as_text=True)
    assert 'The card is held on the site until its day' in sent[-1]
    with c.session_transaction() as s:
        s['admin_authenticated'] = True
    admin = c.get('/admin/schedule_changes/').get_data(as_text=True)
    assert 'held card' in admin and '5 bouts on 2026-12-12, held since 2026-12-09' in admin

    out = A._scrape_all_sources()                                            # the next scrape: still held, not doubled
    assert _names(_held(out)) == CARD and len(out) == 178 and len(_held(fight_store.load_cache())) == 5

    with time_machine.travel('2026-12-12T20:00:00Z', tick=True):             # its day: shown as any card of today is
        today = A._scrape_all_sources()
        assert CARD <= _names(today) and c.get(BIVOL).status_code == 200

    bivol = {'card': 'Dmitry Bivol vs Callum Smith', 'sport': 'Boxing', 'date': '2026-12-12', 'checked': '2026-12-10',
             'evidence': 'x' * 90,
             'fights': [{'fighter1': a, 'fighter2': b} for a, b in sorted(CARD, key=lambda p: p[0] != 'Dmitry Bivol')]}
    _removed(monkeypatch, tmp_path, [bivol])                                 # it is off: taken down by hand
    assert not CARD & _names(fight_store.load_cache())                       # at once, from the stored schedule
    out = A._scrape_all_sources()
    assert not CARD & _names(out) and len(out) == 173 and b'Bivol' not in c.get('/boxing').data
    # its address stays and says so (tests/test_fight_off.py); the entry names no place, which the page can do without
    assert b'This fight is off.' in c.get(BIVOL).data


def test_a_fight_the_source_still_lists_is_taken_down_and_stays_down(data_dir, monkeypatch, tmp_path):
    url = '/boxing-event/ryan-garner-vs-james-jazza-dickens-2027-01-09'
    _stub(monkeypatch, B.parse(read_fixture(EARLIER))['fights'])
    A._scrape_all_sources()
    c = A.app.test_client()
    listed = [f for f in fight_store.load_cache() if f['fighter1'] == 'Ryan Garner']
    assert len(listed) == 1
    _removed(monkeypatch, tmp_path, [GARNER])
    assert not any(f['fighter1'] == 'Ryan Garner' for f in fight_store.load_cache())
    out = A._scrape_all_sources()
    assert len(out) == 58 and not any(f['fighter1'] == 'Ryan Garner' for f in out)
    fix = next(x for x in R.load()['latest']['fixes'] if x['kind'] == 'removed fight')
    assert (fix['card'], fix['state'], fix['listed']) == ('Ryan Garner vs James Dickens', 'postponed', True)
    assert b'Garner' not in c.get('/boxing').data
