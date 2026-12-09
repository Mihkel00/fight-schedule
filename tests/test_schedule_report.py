"""The scrape report: what the sources changed, and which hand fixes still
hold (MISTAKES.md 2026-12-09). The two pages are production's own, both of
9 December 2026: boxingschedule.co before and after it dropped Bivol v Smith,
dropped two cancelled cards and moved Fury v Joshua."""
import datetime
import json
import os

import pytest
import time_machine

import app as A
import fight_store
import pipeline
import schedule_report as R
from conftest import FIXTURES, read_fixture
from scrapers import boxing_scraper as B

EARLIER = 'boxing_rsd_2026-12-09.html'
LATER = 'boxing_rsd_2026-12-09_later.html'
DAY = '2026-12-09'


@pytest.fixture(autouse=True)
def _the_day_it_happened(monkeypatch):
    monkeypatch.setattr(fight_store, 'KEPT_CARDS_FILE', os.path.join(FIXTURES, 'kept_cards_2026-12-09.json'))
    with time_machine.travel('2026-12-09T12:44:00Z', tick=True):
        yield


def _site(name):
    """A page as the site holds it: corrected, with the kept cards."""
    return fight_store.apply_kept_cards(fight_store.apply_time_corrections(B.parse(read_fixture(name))['fights']))


def _report(**kw):
    return R.build(_site(EARLIER), _site(LATER), today=DAY, overrides={}, **kw)


def _mains(items):
    return [x['fight'] for x in items if x['main']]


def _texts(report):
    return ' | '.join(x['text'] for x in report['look'])


# --------------------------------------------------------------- the real day

def test_it_says_which_cards_left_and_which_of_them_is_kept():
    r = _report()
    assert _mains(r['left']) == ['Juan David Cuervo v TBA', 'Dmitry Bivol v Callum Smith', 'Luis Alberto Lopez v Angel Garcia',
                                 'Jokin Garcia v Laid Douadi', 'Ryan Garner v James “Jazza” Dickens']
    bivol = next(x for x in r['left'] if x['fight'] == 'Dmitry Bivol v Callum Smith')
    assert (bivol['days_out'], bivol['kept']) == (3, True)
    lopez = next(x for x in r['left'] if x['fight'].startswith('Luis Alberto Lopez'))
    assert (lopez['days_out'], lopez['kept']) == (4, False)
    assert 'Dmitry Bivol v Callum Smith (2026-12-12, 3 days out): The source no longer lists it; it is kept by hand.' in _texts(r)
    # Kissimmee goes on under a new main event, so the report says the card is still there
    assert ('Luis Alberto Lopez v Angel Garcia (2026-12-13, 4 days out): The source took it off its card and it is off '
            'the site; the rest of the card is still listed.') in _texts(r)
    assert ('Jokin Garcia v Laid Douadi (2026-12-19, 10 days out): The source no longer lists it and it is off the site. '
            'Cancelled, or dropped while on?') in _texts(r)


def test_a_card_a_month_out_is_in_the_report_but_not_in_the_lines_to_read():
    r = _report()
    assert any(x['fight'].startswith('Ryan Garner') and x['days_out'] == 31 for x in r['left'])
    assert 'Garner' not in _texts(r)


def test_an_opponent_being_named_is_not_a_card_leaving():
    r = _report()
    polanco = next(x for x in r['changed'] if x['fight'] == 'Rohan Polanco v TBA')
    assert (polanco['now'], polanco['now_date']) == ('Rohan Polanco v Jorge Lugo Cota', '2026-12-19')
    assert not any('Polanco' in x['fight'] for x in r['left'])
    assert 'Rohan Polanco v TBA (2026-12-19) is now Rohan Polanco v Jorge Lugo Cota at the source.' in _texts(r)


def test_it_says_the_source_moved_fury_v_joshua_and_that_the_checked_time_holds():
    r = _report()
    fury = next(x for x in r['moved'] if x['fight'] == 'Tyson Fury v Anthony Joshua')
    assert (fury['was'], fury['now'], fury['shown'], fury['hand_checked']) == (
        '2026-12-11 19:00', '2026-12-11 17:30', '2026-12-11 23:00', True)
    assert 'the source moved it from 2026-12-11 19:00 to 2026-12-11 17:30. The hand-checked 2026-12-11 23:00 still shows.' in _texts(r)
    fix = next(x for x in r['fixes'] if x['card'] == 'Tyson Fury vs Anthony Joshua')
    assert (fix['state'], fix['bouts']) == ('applied', 12)


def _that_morning():
    """The corrections as they stood that morning, before 17:30 was added: what the next scrape met."""
    old = json.loads(json.dumps(fight_store.load_time_corrections()))
    del next(c for c in old if c['card'].startswith('Tyson Fury'))['times']['2026-12-11 17:30']
    return old


def test_a_checked_time_holds_over_an_estimate_the_entry_never_named():
    old = _that_morning()
    before = fight_store.apply_time_corrections(B.parse(read_fixture(EARLIER))['fights'], old)
    after = fight_store.apply_time_corrections(B.parse(read_fixture(LATER))['fights'], old)
    r = R.build(before, after, today=DAY, corrections=old, kept=[], overrides={})
    fix = next(x for x in r['fixes'] if x['card'] == 'Tyson Fury vs Anthony Joshua')
    assert (fix['state'], fix['source_says'], fix['outlasts']) == ('applied', [], ['2026-12-11 17:30'])
    assert ('Tyson Fury v Anthony Joshua: the source moved it from 2026-12-11 19:00 to 2026-12-11 17:30. '
            'The hand-checked 2026-12-11 23:00 still shows.') in _texts(r)
    assert 'no longer applies' not in _texts(r)


def test_a_correction_the_source_has_walked_away_from_is_named():
    """A time the source no longer calls an estimate is the source's to give."""
    old = _that_morning()
    before = fight_store.apply_time_corrections(B.parse(read_fixture(EARLIER))['fights'], old)
    later = B.parse(read_fixture(LATER))['fights']
    for f in later:
        if f['venue'] == 'Cardiff, Wales' and f['date'] == '2026-12-11':
            f['time_estimated'] = False
    after = fight_store.apply_time_corrections(later, old)
    r = R.build(before, after, today=DAY, corrections=old, kept=[], overrides={})
    fix = next(x for x in r['fixes'] if x['card'] == 'Tyson Fury vs Anthony Joshua')
    assert (fix['state'], fix['source_says'], fix['expects']) == ('not applied', ['2026-12-11 17:30'], ['2026-12-11 19:00'])
    assert ('Tyson Fury vs Anthony Joshua: the hand-checked time no longer applies. The source now says 2026-12-11 17:30; '
            'the correction expects 2026-12-11 19:00.') in _texts(r)
    assert 'The site now shows 2026-12-11 17:30.' in _texts(r)


def test_the_other_hand_fixes_report_their_state():
    states = {x['card']: x['state'] for x in _report()['fixes']}
    assert states['Erislandy Lara vs Tim Tszyu'] == 'applied'
    assert states['Devin Haney vs Liam Paro'] == 'applied'
    assert states['Dmitry Bivol vs Callum Smith'] == 'kept'          # the kept card; its correction waits, card not listed
    kinds = {(x['kind'], x['card']): x['state'] for x in _report()['fixes']}
    assert kinds[('correction', 'Dmitry Bivol vs Callum Smith')] == 'card not listed'


def test_new_fights_are_counted_not_read_out():
    r = _report()
    assert len(r['new']) == 133 and len(_mains(r['new'])) == 23
    assert 'Jarrell Miller v Tony Yoka' in _mains(r['new'])
    assert 'Miller' not in _texts(r)


def test_nothing_changed_says_nothing():
    r = R.build(_site(LATER), _site(LATER), today=DAY, overrides={})
    assert not (r['left'] or r['changed'] or r['moved'] or r['new'] or r['look'])


# ------------------------------------------------------------------ the rules

def _f(f1, f2, day, time='19:00', main=True, **more):
    return dict({'sport': 'Boxing', 'fighter1': f1, 'fighter2': f2, 'date': day, 'time': time, 'time_estimated': True,
                 'venue': 'London, England', 'is_main_event': main}, **more)


def test_a_card_that_ends_on_its_day_has_not_left():
    r = R.build([_f('Ann Alpha', 'Bea Beta', DAY), _f('Cy Gamma', 'Di Delta', '2026-12-08')], [], today=DAY,
                corrections=[], kept=[], overrides={})
    assert not r['left'] and not r['look']


def test_a_sport_whose_scrape_failed_has_nothing_to_compare():
    before = [_f('Ann Alpha', 'Bea Beta', '2026-12-12'), _f('Cy Gamma', 'Di Delta', '2026-12-12', sport='UFC', event_name='UFC 1')]
    r = R.build(before, [], today=DAY, corrections=[], kept=[], overrides={}, sources_ok={'Boxing': False, 'UFC': True})
    assert [x['sport'] for x in r['left']] == ['UFC']


def test_an_undercard_bout_leaving_is_counted_but_is_not_a_line():
    r = R.build([_f('Ann Alpha', 'Bea Beta', '2026-12-12', main=False)], [], today=DAY, corrections=[], kept=[], overrides={})
    assert len(r['left']) == 1 and not r['look']


def test_a_date_move_is_a_move():
    r = R.build([_f('Ann Alpha', 'Bea Beta', '2026-12-12')], [_f('Bea Beta', 'Ann Alpha', '2026-12-19')], today=DAY,
                corrections=[], kept=[], overrides={})
    assert [(x['was'], x['now']) for x in r['moved']] == [('2026-12-12 19:00', '2026-12-19 19:00')]
    assert 'The site now shows 2026-12-19 19:00.' in _texts(r)


def test_an_override_that_matches_nothing_and_a_kept_card_the_source_relists():
    kept = fight_store.load_kept_cards()
    after = [_f('Callum Smith', 'Dmitry Bivol', '2026-12-12')]
    r = R.build(after, after, today=DAY, corrections=[], kept=kept, overrides={'Ann Alpha vs Bea Beta|2026-12-12': '20:00'})
    assert 'Dmitry Bivol vs Callum Smith: the source lists it again' in _texts(r)
    assert 'Time override Ann Alpha vs Bea Beta|2026-12-12 matches no fight.' in _texts(r)


# ------------------------------------------------------ stored, sent once, shown

def test_a_line_is_sent_once_and_the_report_is_stored(data_dir):
    sent = []
    send = lambda subject, body: sent.append((subject, body)) or True
    R.record(_report(), send=send)
    assert len(sent) == 1 and sent[0][0] == '[fightschedule.live] 6 schedule change(s) to look at'
    assert 'Dmitry Bivol v Callum Smith' in sent[0][1] and 'New: 133 fights, 23 main events' in sent[0][1]
    R.record(_report(), send=send)                                   # the same lines again: no second email
    assert len(sent) == 1
    state = R.load()
    assert len(state['reports']) == 2 and state['latest']['look'] and state['last_email']['sent'] is True


def test_a_quiet_source_is_said_once_per_ten_days(data_dir):
    sent = []
    send = lambda subject, body: sent.append(body) or True
    quiet = lambda: R.build(_site(LATER), _site(LATER), today=DAY, overrides={})
    R.record(quiet(), send=send)
    assert not sent
    with time_machine.travel('2026-12-20T12:44:00Z', tick=True):
        R.record(quiet(), send=send)
        R.record(quiet(), send=send)
    assert len(sent) == 1 and 'The Boxing source has listed no new card for 11 days.' in sent[0]
    assert 'UFC source' not in sent[0]


def test_a_report_that_cannot_be_written_does_not_stop_the_scrape(data_dir, monkeypatch):
    monkeypatch.setattr(R._runs, 'write_json_atomic', lambda *a, **k: (_ for _ in ()).throw(OSError('disk full')))
    assert R.record(_report(), send=lambda *a: True)['left']


def _stub(monkeypatch, boxing):
    monkeypatch.setattr(pipeline, 'scrape_boxing_events', lambda: {'fights': boxing, 'outcome': 'parsed', 'layout': 'test'})
    monkeypatch.setattr(pipeline, 'scrape_ufc_events', lambda: {'fights': [], 'outcome': 'parsed', 'layout': 'test'})
    monkeypatch.setitem(pipeline.FLOOR, 'UFC', 0)


def test_a_scrape_writes_the_report_and_changes_nothing_shown(data_dir, monkeypatch):
    import alerts
    sent = []
    monkeypatch.setattr(alerts, 'send', lambda subject, body: sent.append(subject) or True)
    _stub(monkeypatch, B.parse(read_fixture(EARLIER))['fights'])
    first = A._scrape_all_sources()
    latest = R.load()['latest']                                      # a first scrape has nothing to compare with;
    assert not (latest['left'] or latest['moved'] or latest['new'])
    assert [x['key'] for x in latest['look']] == ['relisted|Dmitry Bivol vs Callum Smith']   # the source still lists the kept card
    _stub(monkeypatch, B.parse(read_fixture(LATER))['fights'])
    second = A._scrape_all_sources()
    latest = R.load()['latest']
    assert 'Dmitry Bivol v Callum Smith' in _mains(latest['left']) and len(sent) == 2
    assert next(x for x in latest['left'] if x['fight'] == 'Dmitry Bivol v Callum Smith')['kept'] is True
    monkeypatch.setattr(R, 'build', lambda *a, **k: (_ for _ in ()).throw(RuntimeError('boom')))
    assert len(A._scrape_all_sources()) == len(second)               # a broken report does not break the scrape
    assert len(first) != len(second)


def test_the_debug_api_and_the_admin_show_it(data_dir):
    R.record(_report(), send=lambda *a: True)
    c = A.app.test_client()
    d = c.get('/api/debug/state?part=changes', headers={'Authorization': 'Bearer t'}).get_json()
    assert d['latest']['look'] and d['email_on'] is False and len(d['reports']) == 1
    assert c.get('/admin/schedule_changes/').status_code == 302      # not without logging in
    with c.session_transaction() as s:
        s['admin_authenticated'] = True
    page = c.get('/admin/schedule_changes/')
    text = page.get_data(as_text=True)
    assert page.status_code == 200
    assert 'Dmitry Bivol v Callum Smith (2026-12-12, 3 days out)' in text
    assert 'Tyson Fury vs Anthony Joshua' in text and 'kept card' in text


def test_the_admin_page_before_any_report(data_dir):
    c = A.app.test_client()
    with c.session_transaction() as s:
        s['admin_authenticated'] = True
    page = c.get('/admin/schedule_changes/')
    assert page.status_code == 200 and b'No scrape has written a report yet.' in page.data
