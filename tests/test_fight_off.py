"""What the event pages tell search engines (MISTAKES.md 2026-12-09): an
estimated start goes out as the day alone, and a fight a person has confirmed
off keeps its address and says so. The pages are production's own, both of
9 December 2026; the two fights that are off are the ones that were."""
import datetime
import json
import re

import pytest
import time_machine

import app as A
import fight_store
import pipeline
import schedule_report as R
import site_pages
import structured_data as LD
from conftest import read_fixture
from scrapers import boxing_scraper as B

EARLIER = 'boxing_rsd_2026-12-09.html'       # lists Lopez v Garcia and Garner v Dickens
LATER = 'boxing_rsd_2026-12-09_later.html'   # lists neither; Kissimmee goes on under another main event
DAY = '2026-12-09'
LOPEZ_URL = '/boxing-event/luis-alberto-lopez-vs-angel-garcia-2026-12-13'
GARNER_URL = '/boxing-event/ryan-garner-vs-james-“jazza”-dickens-2027-01-09'
LOPEZ = {'card': 'Luis Alberto Lopez vs Angel Garcia', 'sport': 'Boxing', 'status': 'cancelled', 'date': '2026-12-13',
         'time': '00:00', 'estimated': True, 'venue': 'Kissimmee, Fla.', 'location': 'Kissimmee, Fla.', 'checked': DAY,
         'evidence': 'BoxingScene (8 Dec 2026): Lopez withdrew with an injured bicep and Valle with the flu; the card goes ahead.',
         'fights': [{'fighter1': 'Luis Alberto Lopez', 'fighter2': 'Angel Garcia'},
                    {'fighter1': 'Dominic Valle', 'fighter2': 'Frency Fortunato Saya'}]}
GARNER = {'card': 'Ryan Garner vs James Dickens', 'sport': 'Boxing', 'status': 'postponed', 'date': '2027-01-09',
          'time': '19:00', 'estimated': True, 'venue': 'Bournemouth, England', 'location': 'Bournemouth, England', 'checked': DAY,
          'evidence': 'BBC Sport (30 Nov 2026): postponed after Garner suffered an injury; Queensberry will give updates in due course.',
          'fights': [{'fighter1': 'Ryan Garner', 'fighter2': 'James “Jazza” Dickens'}]}


@pytest.fixture(autouse=True)
def _the_day_it_happened(monkeypatch):
    # a test that moves the clock makes the stored schedule look stale; no scrape may start behind it
    monkeypatch.setattr(pipeline, '_refresh_cache', lambda wait=False: None)
    with time_machine.travel('2026-12-09T14:00:00Z', tick=True):
        yield


def _site(name):
    A._runs.write_json_atomic(A.CACHE_FILE, {'timestamp': datetime.datetime.now().isoformat(),
                                             'fights': B.parse(read_fixture(name))['fights']})
    return A.app.test_client()


def _off(monkeypatch, tmp_path, entries):
    path = tmp_path / 'removed_fights.json'
    path.write_text(json.dumps(entries), encoding='utf-8')
    monkeypatch.setattr(fight_store, 'REMOVED_FIGHTS_FILE', str(path))


def _event(page):
    """The page's SportsEvent markup."""
    for m in re.finditer(r'<script type="application/ld\+json">(.*?)</script>', page.get_data(as_text=True), re.S):
        d = json.loads(m.group(1))
        if d.get('@type') == 'SportsEvent':
            return d
    return None


def _boxing_url(f):
    return f"/boxing-event/{A._to_slug(f['fighter1'])}-vs-{A._to_slug(f['fighter2'])}-{f['date']}"


# ------------------------------------------------- an estimate is not a clock time

def test_an_estimated_start_is_the_day_alone_and_the_day_is_the_us_one():
    assert LD._dates('2026-12-11', '00:00', 4, estimated=True) == {'startDate': '2026-12-10', 'endDate': '2026-12-10'}   # 7pm ET Thursday
    assert LD._dates('2026-12-11', '19:00', 4, estimated=True) == {'startDate': '2026-12-11', 'endDate': '2026-12-11'}
    assert LD._dates('2026-12-11', '23:00', 4) == {'startDate': '2026-12-11T23:00:00Z', 'endDate': '2026-12-12T03:00:00Z'}
    assert LD._dates('2026-12-12', 'TBA', 4, estimated=True) == {'startDate': '2026-12-12', 'endDate': '2026-12-12'}


def test_every_card_on_the_page_says_no_more_than_the_site_knows(data_dir):
    """A clock time in the markup only where a person has checked it."""
    c = _site(EARLIER)
    mains = [f for f in fight_store.load_cache() if f['sport'] == 'Boxing' and f.get('is_main_event') and f['date'] >= DAY]
    assert len(mains) > 15
    exact = set()
    for f in mains:
        ev = _event(c.get(_boxing_url(f)))
        checked = f['time'] != 'TBA' and not f.get('time_estimated')
        assert ('T' in ev['startDate']) == checked, f['fighter1']
        assert ev['eventStatus'] == 'https://schema.org/EventScheduled'
        assert all(s['startDate'] == ev['startDate'] for s in ev.get('subEvent', []))
        if checked:
            exact.add(f['fighter1'])
    # the cards whose times were checked by hand, and no other
    assert exact == {'Tyson Fury', 'Erislandy Lara', 'Michel Soro', 'Devin Haney', 'Jake Paul', 'Dmitry Bivol'}


def test_a_seven_pm_eastern_estimate_is_the_evening_before_utc(data_dir):
    c = _site(EARLIER)
    lopez = next(f for f in fight_store.load_cache() if f['fighter1'] == 'Luis Alberto Lopez')
    assert (lopez['date'], lopez['time'], lopez['time_estimated']) == ('2026-12-13', '00:00', True)
    page = c.get(LOPEZ_URL)
    assert _event(page)['startDate'] == '2026-12-12'
    assert 'Saturday 12 December 2026' in page.get_data(as_text=True)          # the day the page's own text gives
    fury = _event(c.get('/boxing-event/tyson-fury-vs-anthony-joshua-2026-12-11'))
    assert (fury['startDate'], fury['endDate']) == ('2026-12-11T23:00:00Z', '2026-12-12T03:00:00Z')


# ------------------------------------------------------- a fight that is off

def test_the_shipped_list_is_two_fights_with_who_says_so():
    import os
    from conftest import ROOT
    with open(os.path.join(ROOT, 'removed_fights.json'), encoding='utf-8') as f:
        shipped = json.load(f)
    for e in shipped:
        assert e.get('status', 'cancelled') in fight_store.REMOVED_STATUSES
        if fight_store.removed_status(e) != 'removed':                          # it has a page: say where it was
            assert e['venue'] and e['location'] and site_pages._off_paths(e)
            assert fight_store.clean_override_time(e['time']) == e['time'] if e.get('time') else True


def test_a_cancelled_fight_keeps_its_page_and_says_so(data_dir, monkeypatch, tmp_path):
    c = _site(LATER)
    assert c.get(LOPEZ_URL).status_code == 404                                  # as it was: gone from the source, no page
    _off(monkeypatch, tmp_path, [LOPEZ])
    page = c.get(LOPEZ_URL)
    text = page.get_data(as_text=True)
    assert page.status_code == 200
    assert '<title>Luis Alberto Lopez vs Angel Garcia: Cancelled</title>' in text
    assert '<h1 class="mc-h nf-h" id="off-h" tabindex="-1">Luis Alberto Lopez vs Angel Garcia</h1>' in text
    assert 'This fight is off. It was set for Saturday 12 December 2026 in Kissimmee, Fla.</p>' in text
    assert 'Also off: Dominic Valle vs Frency Fortunato Saya.' in text
    assert ('The rest of the card goes ahead: <a href="/boxing-event/amador-mendez-vs-moises-garcia-zenteno-2026-12-13">'
            'Amador Mendez vs Moises Garcia Zenteno</a>.') in text
    assert 'content="index, follow' in text and 'noindex' not in text
    assert f'<link rel="canonical" href="https://fightschedule.live{LOPEZ_URL}">' in text
    ev = _event(page)
    assert ev['eventStatus'] == 'https://schema.org/EventCancelled'
    assert (ev['name'], ev['startDate'], ev['location']['name']) == ('Luis Alberto Lopez vs Angel Garcia', '2026-12-12', 'Kissimmee, Fla.')
    assert [p['name'] for p in ev['competitor']] == ['Luis Alberto Lopez', 'Angel Garcia']
    message = re.search(r'<div class="mc-msg">(.*?)</div>', text, re.S).group(1)
    assert 'Watch' not in message and message.count('<a ') == 1                 # nothing to watch on a fight that is off


def test_its_other_addresses_go_to_the_page(data_dir, monkeypatch, tmp_path):
    c = _site(LATER)
    _off(monkeypatch, tmp_path, [LOPEZ])
    for other in ('/boxing-event/angel-garcia-vs-luis-alberto-lopez-2026-12-13',
                  '/boxing-event/dominic-valle-vs-frency-fortunato-saya-2026-12-13'):
        r = c.get(other)
        assert r.status_code == 301 and r.headers['Location'].endswith(LOPEZ_URL)
    assert c.get('/boxing-event/luis-alberto-lopez-vs-angel-garcia-2026-12-14').status_code == 404     # another day is another fight


def test_a_postponed_fight_says_postponed(data_dir, monkeypatch, tmp_path):
    c = _site(LATER)
    _off(monkeypatch, tmp_path, [GARNER])
    page = c.get(GARNER_URL)
    text = page.get_data(as_text=True)
    assert page.status_code == 200 and 'Postponed<span class="sep"' in text
    assert 'This fight is postponed. No new date has been given. It was set for Saturday 9 January 2027 in Bournemouth, England.' in text
    assert 'The rest of the card' not in text and 'Also off' not in text
    ev = _event(page)
    assert (ev['eventStatus'], ev['startDate']) == ('https://schema.org/EventPostponed', '2027-01-09')


def test_the_fight_is_out_of_the_schedule_while_its_page_stands(data_dir, monkeypatch, tmp_path):
    """The source still lists it (the earlier page does): off the lists, the feeds' source and the sitemap's cards."""
    c = _site(EARLIER)
    assert b'Luis Alberto Lopez' in c.get('/boxing').data and _event(c.get(LOPEZ_URL))['eventStatus'].endswith('EventScheduled')
    _off(monkeypatch, tmp_path, [LOPEZ, GARNER])
    names = {f['fighter1'] for f in fight_store.load_cache()}
    assert not {'Luis Alberto Lopez', 'Dominic Valle', 'Ryan Garner'} & names
    assert b'Luis Alberto Lopez' not in c.get('/boxing').data and b'Garner' not in c.get('/').data
    page = c.get(LOPEZ_URL)
    assert page.status_code == 200 and _event(page)['eventStatus'].endswith('EventCancelled')
    assert 'The rest of the card' not in page.get_data(as_text=True)            # both its bouts are off: no card left to point to


def test_a_listing_that_was_never_a_fight_has_no_page(data_dir, monkeypatch, tmp_path):
    c = _site(EARLIER)
    _off(monkeypatch, tmp_path, [dict(LOPEZ, status='removed')])
    assert c.get(LOPEZ_URL).status_code == 404
    assert not any(f['fighter1'] == 'Luis Alberto Lopez' for f in fight_store.load_cache())
    _off(monkeypatch, tmp_path, [dict(LOPEZ, status='Called Off')])             # a word the site does not know: cancelled
    assert _event(c.get(LOPEZ_URL))['eventStatus'].endswith('EventCancelled')


def test_the_sitemap_has_the_page_until_its_day_and_the_page_goes_with_old_results(data_dir, monkeypatch, tmp_path):
    c = _site(LATER)
    _off(monkeypatch, tmp_path, [LOPEZ, GARNER])
    sitemap = c.get('/sitemap.xml').get_data(as_text=True)
    assert f'<loc>https://fightschedule.live{LOPEZ_URL}</loc>\n    <lastmod>{DAY}</lastmod>' in sitemap
    assert 'ryan-garner-vs-james' in sitemap and 'dominic-valle' not in sitemap     # one page a card
    with time_machine.travel('2026-12-20T12:00:00Z', tick=True):
        assert c.get(LOPEZ_URL).status_code == 200                              # still says cancelled
        sitemap = c.get('/sitemap.xml').get_data(as_text=True)
        assert 'luis-alberto-lopez' not in sitemap and 'ryan-garner-vs-james' in sitemap
    with time_machine.travel('2027-03-01T12:00:00Z', tick=True):
        assert c.get(LOPEZ_URL).status_code == 404                              # as long ago as a result is kept


def test_a_whole_ufc_night_that_is_off(data_dir, monkeypatch, tmp_path):
    c = _site(LATER)
    night = {'card': 'UFC Fight Night: Alpha vs. Beta', 'sport': 'UFC', 'status': 'cancelled', 'date': '2026-12-20',
             'event_name': 'UFC Fight Night: Alpha vs. Beta', 'venue': 'UFC APEX', 'location': 'Las Vegas', 'checked': DAY,
             'evidence': 'x' * 90, 'fights': [{'fighter1': 'Ann Alpha', 'fighter2': 'Bea Beta'}]}
    _off(monkeypatch, tmp_path, [night, dict(night, card='One bout', event_name=None, date='2026-12-27')])
    page = c.get('/event/ufc-fight-night-alpha-vs.-beta-2026-12-20')        # the address the night had, full stop and all
    assert page.status_code == 200 and '<title>UFC Fight Night: Alpha vs. Beta: Cancelled' in page.get_data(as_text=True)
    ev = _event(page)
    assert (ev['name'], ev['eventStatus'], ev['sport']) == ('UFC Fight Night: Alpha vs. Beta', 'https://schema.org/EventCancelled', 'Mixed Martial Arts')
    assert len(site_pages.off_pages()) == 1                                     # one bout off a UFC card has no page of its own


def test_the_report_knows_a_cancelled_entry_does_something_whatever_the_source_lists():
    later = fight_store.apply_time_corrections(B.parse(read_fixture(LATER))['fights'])
    r = R.build(later, later, today=DAY, kept=[], overrides={}, removed=[LOPEZ, GARNER], listed_raw=later)
    assert [(x['card'], x['state'], x['listed']) for x in r['fixes'] if x['kind'] == 'removed fight'] == \
        [('Luis Alberto Lopez vs Angel Garcia', 'cancelled', False), ('Ryan Garner vs James Dickens', 'postponed', False)]
    assert not any('can go' in x['text'] for x in r['look'])
