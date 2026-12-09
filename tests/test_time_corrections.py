"""Start times: what the source calls an estimate is kept as one, and a
hand-checked time replaces the source's until the source gives a time it does
not call an estimate, or moves the day (MISTAKES.md 2026-12-09). The pages are production's own, saved on
9 December 2026: boxingschedule.co and ESPN's February scoreboard."""
import datetime
import json
import re

import app as A
import fight_store
import pipeline
from conftest import read_fixture
from scrapers import boxing_scraper as B, ufc_scraper as U

BOXING = 'boxing_rsd_2026-12-09.html'
ESPN_FEB = 'espn_scoreboard_202702_2026-12-09.json'
SYDNEY = 'UFC Fight Night: Salkilld vs. Saint Denis'
CLEVELAND = 'UFC Fight Night: Pyfer vs. Nickal'


def _boxing():
    return B.parse(read_fixture(BOXING))['fights']


def _ufc_feb():
    out = []
    for event in json.loads(read_fixture(ESPN_FEB))['events']:
        out.extend(U.parse_event(event, '202702', fetch_detail=False)[0])
    return out


def _card(fights, venue, date):
    return [f for f in fights if f['venue'] == venue and (f.get('source_start') or f['date'])[:10] == date]


# ------------------------------------------------- the source's own "estimated"

def test_every_time_the_source_calls_estimated_is_estimated():
    """All ten times on the page sit under "Estimated event start"."""
    fights = _boxing()
    timed = [f for f in fights if f['time'] != 'TBA']
    assert len(fights) == 59 and len(timed) == 46
    assert all(f['time_estimated'] for f in timed)
    fury = next(f for f in fights if f['fighter1'] == 'Tyson Fury')
    assert (fury['date'], fury['time'], fury['time_estimated']) == ('2026-12-11', '19:00', True)   # 2 pm ET
    haney = next(f for f in fights if f['fighter1'] == 'Devin Haney')
    assert (haney['date'], haney['time']) == ('2026-12-20', '00:00')        # 7 pm ET Saturday is Sunday in UTC


def test_no_time_at_the_source_is_a_guess_or_tba_never_firm():
    fights = _boxing()
    lara = next(f for f in fights if f['fighter1'] == 'Erislandy Lara')      # no time on the page: venue guess
    assert (lara['date'], lara['time'], lara['time_estimated']) == ('2026-12-12', '10:00', True)
    bivol = next(f for f in fights if f['fighter1'] == 'Dmitry Bivol')       # a venue the guesses do not know
    assert (bivol['time'], bivol['time_estimated']) == ('TBA', False)


def _rsd(label, extra=''):
    return f'''<html><body><article class="rsd-event" data-date="2026-12-11">
      <div class="rsd-card"><div class="rsd-card-head"><h2>Ann Alpha vs. Bea Beta</h2></div>
      <p class="rsd-venue"><span>Cardiff, Wales</span></p>
      <div class="rsd-time"><div><span class="rsd-label">{label}</span>
        <time datetime="2026-12-11T18:00:00-05:00">6:00 pm ET</time><small>Fri, Dec 11</small>
        <time datetime="2026-12-11T23:00:00+00:00">11:00 pm GMT</time></div></div>{extra}
      </div></article></body></html>'''.encode()


def test_a_start_time_the_source_does_not_call_estimated_is_firm():
    ring = ('<div class="rsd-time rsd-ringwalks"><div><span class="rsd-label">Estimated ring walks</span>'
            '<time datetime="2026-12-11T20:00:00-05:00">8:00 pm ET</time></div></div>')
    firm = B.parse(_rsd('Event start', ring))['fights'][0]       # the ring walks are an estimate, the start is not
    assert (firm['time'], firm['time_estimated']) == ('23:00', False)
    for label in ('Estimated event start', 'Approx. start', 'Expected event start'):
        assert B.parse(_rsd(label))['fights'][0]['time_estimated'] is True, label


def test_the_label_after_the_time_counts_too():
    """The mid-2026 layout: "2:00 pm ET / 7:00 pm UK · Estimated event start time"."""
    main = B.parse(read_fixture('boxing_rscard_synthetic.html'))['fights'][0]
    assert (main['time'], main['time_estimated']) == ('18:00', True)


def test_the_october_page_said_estimated_too():
    """The label was there when the fixture was saved; the parser had dropped it."""
    fights = B.parse(read_fixture('boxing_rsd_2026-10-02.html'))['fights']
    assert all(f['time_estimated'] for f in fights if f['time'] != 'TBA')


# ------------------------------------------------------- the corrections file

def test_the_shipped_corrections_say_what_they_replace_and_why():
    stamp = re.compile(r'\d{4}-\d{2}-\d{2} \d{2}:\d{2}$')
    said = re.compile(r'\d{4}-\d{2}-\d{2} (\d{2}:\d{2}|TBA)$')        # the source may have given no time at all
    entries = fight_store.load_time_corrections()
    assert entries, 'time_corrections.json is missing or unreadable'
    for c in entries:
        assert c['sport'] in ('UFC', 'Boxing')
        assert c.get('venue') or c.get('event_name'), c['card']          # a card, never a whole sport
        assert c['times'] and all(said.match(k) and stamp.match(v) for k, v in c['times'].items()), c['card']
        assert all(datetime.datetime.strptime(v, '%Y-%m-%d %H:%M') for v in c['times'].values())
        assert re.match(r'\d{4}-\d{2}-\d{2}$', c['checked']) and len(c['evidence']) > 40, c['card']


def test_fury_v_joshua_is_the_netflix_main_card():
    fights = fight_store.apply_time_corrections(_boxing())
    card = _card(fights, 'Cardiff, Wales', '2026-12-11')
    assert len(card) == 10
    assert all((f['date'], f['time'], f['time_estimated']) == ('2026-12-11', '23:00', False) for f in card)
    assert all(f['source_start'] == '2026-12-11 19:00' for f in card)
    other = _card(fights, 'Cardiff, Wales', '2026-12-10')                 # the night before, same city
    assert other and all(f['time'] == '19:00' and f['time_estimated'] and 'source_start' not in f for f in other)


def test_fury_v_joshua_stays_the_main_card_now_the_source_gives_the_early_prelims():
    # On 9 December the source moved its estimate from 7 pm to 5.30 pm UK, the first bout of the day.
    bout = {'sport': 'Boxing', 'fighter1': 'Tyson Fury', 'fighter2': 'Anthony Joshua', 'venue': 'Cardiff, Wales',
            'date': '2026-12-11', 'time': '17:30', 'time_estimated': True}
    night_before = dict(bout, fighter1='Jeamie Tshikeva', fighter2='Justis Huni', date='2026-12-10', time='19:00')
    fury, huni = fight_store.apply_time_corrections([dict(bout), night_before])
    assert (fury['date'], fury['time'], fury['time_estimated'], fury['source_start']) == ('2026-12-11', '23:00', False, '2026-12-11 17:30')
    assert huni['time'] == '19:00' and 'source_start' not in huni


def test_lara_v_tszyu_is_sunday_noon_on_the_gold_coast():
    card = _card(fight_store.apply_time_corrections(_boxing()), 'Gold Coast, Australia', '2026-12-12')
    assert len(card) == 6
    assert all((f['date'], f['time'], f['time_estimated']) == ('2026-12-13', '02:00', False) for f in card)
    local = datetime.datetime(2026, 12, 13, 2, 0, tzinfo=datetime.timezone.utc).astimezone(B.ZoneInfo('Australia/Brisbane'))
    assert local.strftime('%A %H:%M') == 'Sunday 12:00'


def test_three_more_cards_stand_at_the_broadcasters_start():
    fights = fight_store.apply_time_corrections(_boxing())
    for venue, said, now, bouts in (('Monte Carlo, Monaco', '2026-12-12 21:00', '2026-12-12 18:00', 5),
                                    ('San Francisco', '2026-12-20 00:00', '2026-12-20 01:00', 2),
                                    ('Dubai, United Arab Emirates', '2026-12-24 17:00', '2026-12-24 19:00', 1)):
        card = _card(fights, venue, said[:10])
        assert len(card) == bouts, venue
        assert all(f"{f['date']} {f['time']}" == now and f['time_estimated'] is False for f in card), venue
        assert all(f['source_start'] == said for f in card), venue
        assert said[:10] == now[:10]                                      # no address moves with these three
    local = datetime.datetime(2026, 12, 24, 19, 0, tzinfo=datetime.timezone.utc).astimezone(B.ZoneInfo('Asia/Dubai'))
    assert local.strftime('%H:%M') == '23:00'


def test_a_card_the_source_gives_no_time_for_can_be_given_one():
    before = _card(_boxing(), 'Ekatirinburg, Russia', '2026-12-12')
    assert len(before) == 5 and all(f['time'] == 'TBA' and not f['time_estimated'] for f in before)
    card = _card(fight_store.apply_time_corrections(_boxing()), 'Ekatirinburg, Russia', '2026-12-12')
    assert len(card) == 5
    assert all((f['date'], f['time'], f['time_estimated']) == ('2026-12-12', '19:00', False) for f in card)
    assert all(f['source_start'] == '2026-12-12 TBA' for f in card)


def test_a_card_whose_time_was_not_found_is_left_as_the_source_has_it():
    # Lopez v Garcia: the arena's first fight is 6 pm ET, the broadcast's start is not established.
    card = _card(fight_store.apply_time_corrections(_boxing()), 'Kissimmee, Fla.', '2026-12-13')
    assert card and all(f['time'] == '00:00' and f['time_estimated'] and 'source_start' not in f for f in card)


def test_espn_has_february_early_and_the_corrections_put_it_right():
    """ESPN: Sydney 19:00 / 22:00 UTC, Cleveland 20:00 / 22:00. UFC.com: prelims 5 pm EST, main card 8 pm EST."""
    raw = _ufc_feb()
    assert sorted({f['time'] for f in raw if f['event_name'] == SYDNEY}) == ['19:00', '22:00']
    fights = fight_store.normalize_ufc_cards(fight_store.apply_time_corrections(raw))
    for name, n_main in ((SYDNEY, 6), (CLEVELAND, 1)):
        card = [f for f in fights if f['event_name'] == name]
        main = [f for f in card if f['card_type'] == 'Main Card']
        prelims = [f for f in card if f['card_type'] == 'Prelims']
        assert len(main) == n_main and prelims
        day = '2027-02-06' if name == SYDNEY else '2027-02-13'
        nxt = '2027-02-07' if name == SYDNEY else '2027-02-14'
        assert all((f['date'], f['time']) == (nxt, '01:00') for f in main), name          # 8 pm EST
        assert all((f['date'], f['time']) == (day, '22:00') for f in prelims), name       # 5 pm EST
        assert 'time_estimated' not in main[0]                    # nothing said about it: left as it was
    untouched = [f for f in fights if f['event_name'] == 'UFC 337']
    assert untouched and all('source_start' not in f for f in untouched)


def test_a_corrected_fight_is_not_corrected_again():
    """Sydney's prelims move to 22:00, which is also what the main card was moved from."""
    once = fight_store.apply_time_corrections(_ufc_feb())
    snapshot = [(f['fighter1'], f['date'], f['time']) for f in once]
    twice = fight_store.apply_time_corrections(once)
    assert [(f['fighter1'], f['date'], f['time']) for f in twice] == snapshot
    crute = next(f for f in twice if f['fighter2'] == 'Jimmy Crute')
    assert (crute['date'], crute['time'], crute['source_start']) == ('2027-02-06', '22:00', '2027-02-06 19:00')


def _cardiff(change, corrections=None, drop=()):
    """The page with Friday's Cardiff card changed at the source, then corrected."""
    fights = [f for f in _boxing() if f['fighter1'] not in drop]
    for f in fights:
        if f['venue'] == 'Cardiff, Wales' and f['date'] == '2026-12-11':
            f.update(change)
    return fight_store.apply_time_corrections(fights, corrections)


def _only_1900():
    """The Fury entry as first written: it names 19:00 and nothing else."""
    rules = json.loads(json.dumps(fight_store.load_time_corrections()))
    fury = next(c for c in rules if c['card'].startswith('Tyson Fury'))
    fury['times'] = {'2026-12-11 19:00': '2026-12-11 23:00'}
    return rules


def test_a_checked_time_outlasts_the_sources_next_estimate():
    """What happened on 9 December: 19:00 became 17:30, still an estimate, and
    the checked 23:00 was gone until somebody added the new time by hand."""
    card = _card(_cardiff({'time': '17:30'}, _only_1900()), 'Cardiff, Wales', '2026-12-11')
    assert len(card) == 10
    assert all((f['time'], f['time_estimated'], f['source_start']) == ('23:00', False, '2026-12-11 17:30') for f in card)
    tba = next(f for f in _cardiff({'time': 'TBA'}, _only_1900()) if f['fighter1'] == 'Tyson Fury')
    assert (tba['time'], tba['source_start']) == ('23:00', '2026-12-11 TBA')


def test_a_time_the_source_gives_as_firm_wins():
    fury = next(f for f in _cardiff({'time': '22:30', 'time_estimated': False}, _only_1900()) if f['fighter1'] == 'Tyson Fury')
    assert (fury['time'], fury['time_estimated']) == ('22:30', False) and 'source_start' not in fury


def test_a_card_the_source_moves_to_another_day_wins():
    fury = next(f for f in _cardiff({'date': '2026-12-12'}, _only_1900()) if f['fighter1'] == 'Tyson Fury')
    assert (fury['date'], fury['time'], fury['time_estimated']) == ('2026-12-12', '19:00', True) and 'source_start' not in fury


def test_only_the_card_the_entry_names_keeps_its_checked_time():
    """Cardiff has a card on the Thursday too, and one day Fury v Joshua may not be on the Friday's."""
    out = _cardiff({'time': '17:30'}, _only_1900())
    thursday = _card(out, 'Cardiff, Wales', '2026-12-10')
    assert thursday and not any(f.get('source_start') for f in thursday)
    without = _card(_cardiff({'time': '17:30'}, _only_1900(), drop=('Tyson Fury',)), 'Cardiff, Wales', '2026-12-11')
    assert len(without) == 9 and all(f['time'] == '17:30' and 'source_start' not in f for f in without)


def test_an_entry_with_two_starts_on_a_day_never_guesses():
    """UFC: prelims and main card have their own corrected starts, so a time the entry does not name is left alone."""
    fights = _ufc_feb()
    sydney = [f for f in fights if f['event_name'] == SYDNEY]
    assert sydney
    for f in sydney:
        f['time'], f['time_estimated'] = '20:30', True
    out = fight_store.apply_time_corrections(fights)
    assert all(f['time'] == '20:30' and 'source_start' not in f for f in out if f['event_name'] == SYDNEY)


def test_a_correction_needs_the_whole_match():
    rule = [{'sport': 'Boxing', 'venue': 'Cardiff, Wales', 'times': {'2026-12-11 19:00': '2026-12-11 23:00'}}]
    base = {'fighter1': 'A', 'fighter2': 'B', 'sport': 'Boxing', 'venue': 'Cardiff, Wales', 'date': '2026-12-11', 'time': '19:00'}
    for change in ({'venue': 'London'}, {'sport': 'UFC'}, {'date': '2026-12-12'}, {'time': 'TBA'}):
        f = fight_store.apply_time_corrections([dict(base, **change)], rule)[0]
        assert 'source_start' not in f, change
    assert fight_store.apply_time_corrections([dict(base)], rule)[0]['time'] == '23:00'
    no_card = [{'sport': 'Boxing', 'times': {'2026-12-11 19:00': '2026-12-11 23:00'}}]     # names no card
    assert fight_store.apply_time_corrections([dict(base)], no_card)[0]['time'] == '19:00'


# ------------------------------------------------------ through the site itself

def _stub(monkeypatch, boxing, ufc):
    monkeypatch.setattr(pipeline, 'scrape_boxing_events', lambda: {'fights': boxing, 'outcome': 'parsed', 'layout': 'test'})
    monkeypatch.setattr(pipeline, 'scrape_ufc_events', lambda: {'fights': ufc, 'outcome': 'parsed', 'layout': 'test'})


def test_a_scrape_stores_the_corrected_times_once(data_dir, monkeypatch):
    _stub(monkeypatch, _boxing(), _ufc_feb())
    monkeypatch.setitem(pipeline.FLOOR, 'UFC', 1)
    out = A._scrape_all_sources()
    lara = [f for f in out if 'Lara' in f['fighter1'] and 'Tszyu' in f['fighter2']]
    assert [(f['date'], f['time']) for f in lara] == [('2026-12-13', '02:00')]            # not on the 12th as well
    stored = fight_store.load_cache()
    fury = next(f for f in stored if f['fighter1'] == 'Tyson Fury')
    assert (fury['time'], fury['time_estimated'], fury['source_start']) == ('23:00', False, '2026-12-11 19:00')
    whittaker = next(f for f in stored if f['fighter1'] == 'Robert Whittaker')
    assert (whittaker['date'], whittaker['time'], whittaker['card_type']) == ('2027-02-07', '01:00', 'Main Card')
    assert fight_store.load_last_good('Boxing') and all(
        f['time'] == '23:00' for f in fight_store.load_last_good('Boxing') if f['fighter1'] == 'Tyson Fury')


def test_a_cache_written_before_the_correction_is_put_right_on_load(data_dir):
    """The deploy does not wait for the next scrape, and a card keeps its labels."""
    old = fight_store.normalize_ufc_cards(_ufc_feb()) + _boxing()
    A._runs.write_json_atomic(A.CACHE_FILE, {'timestamp': datetime.datetime.now().isoformat(), 'fights': old})
    for _ in range(2):                                           # loading twice changes nothing more
        fights = fight_store.load_cache()
        sydney = [f for f in fights if f.get('event_name') == SYDNEY]
        assert [(f['time'], f['card_type']) for f in sydney if f['fighter1'] == 'Benoît Saint Denis'] == [('01:00', 'Main Card')]
        assert all((f['date'], f['time']) == ('2027-02-06', '22:00') for f in sydney if f['card_type'] == 'Prelims')
        assert sydney[0]['fighter1'] == 'Benoît Saint Denis'      # still the card's first bout
        assert next(f for f in fights if f['fighter1'] == 'Tyson Fury')['time'] == '23:00'


def test_the_archive_keeps_what_the_source_said(data_dir):
    assert 'source_start' in fight_store._ARCHIVE_FIELDS
    fights = fight_store.apply_time_corrections(_boxing())
    for f in fights:
        f['date'] = f['date'].replace('2026-12', '2026-09')     # make the cards past, as on the fixtures' day
    fight_store.archive_results(fights)
    fury = next(f for f in fight_store.load_results_archive() if f['fighter1'] == 'Tyson Fury')
    assert fury['source_start'] == '2026-12-11 19:00' and fury['time'] == '23:00'


def test_the_old_address_of_a_moved_boxing_card_goes_to_the_new_one(data_dir):
    A._runs.write_json_atomic(A.CACHE_FILE, {'timestamp': datetime.datetime.now().isoformat(), 'fights': _boxing()})
    c = A.app.test_client()
    new = '/boxing-event/erislandy-lara-vs-tim-tszyu-2026-12-13'
    r = c.get('/boxing-event/erislandy-lara-vs-tim-tszyu-2026-12-12')
    assert r.status_code == 301 and r.headers['Location'].endswith(new)
    page = c.get(new)
    assert page.status_code == 200 and b'Tszyu' in page.data
    under = c.get('/boxing-event/jermell-charlo-vs-brock-jarvis-2026-12-12')            # an undercard bout's address
    assert under.status_code == 301 and under.headers['Location'].endswith('/boxing-event/jermell-charlo-vs-brock-jarvis-2026-12-13')
    assert c.get('/boxing-event/erislandy-lara-vs-tim-tszyu-2026-12-14').status_code == 404
    assert c.get('/boxing-event/tyson-fury-vs-anthony-joshua-2026-12-11').status_code == 200   # same day: same address


def test_the_fight_page_shows_a_checked_time_plain_and_an_estimate_marked(data_dir):
    A._runs.write_json_atomic(A.CACHE_FILE, {'timestamp': datetime.datetime.now().isoformat(), 'fights': _boxing()})
    c = A.app.test_client()
    fury = c.get('/boxing-event/tyson-fury-vs-anthony-joshua-2026-12-11').get_data(as_text=True)
    assert 'data-utc-time="23:00" data-date="2026-12-11" data-estimated="false"' in fury
    haney = c.get('/boxing-event/devin-haney-vs-liam-paro-2026-12-20').get_data(as_text=True)
    assert 'data-utc-time="01:00" data-date="2026-12-20" data-estimated="false"' in haney
    bivol = c.get('/boxing-event/dmitry-bivol-vs-callum-smith-2026-12-12').get_data(as_text=True)
    assert 'data-utc-time="19:00" data-date="2026-12-12" data-estimated="false"' in bivol
    assert 'Start time not announced' not in bivol
    lopez = c.get('/boxing-event/luis-alberto-lopez-vs-angel-garcia-2026-12-13').get_data(as_text=True)
    assert 'data-utc-time="00:00" data-date="2026-12-13" data-estimated="true"' in lopez
    assert 'Estimated' in lopez and 'around 7pm ET' in lopez
