"""Wikipedia standing in for ESPN (scrapers/ufc_wikipedia.py). The fixtures are
Wikipedia's two answers of 23 December 2026 and the site's UFC fights that day,
three days after ESPN stopped answering."""
import json
from datetime import date, datetime

import pytest
import time_machine

import app as A
import fight_store
import pipeline
import runs
from conftest import read_fixture
from scrapers import ufc_wikipedia as W

DAY = date(2026, 12, 23)
ESPN_LAST = '2026-12-20T13:35:59Z'


@pytest.fixture(autouse=True)
def _backup_day():
    with time_machine.travel('2026-12-23T12:00:00Z', tick=True):
        yield


@pytest.fixture
def wiki(monkeypatch, data_dir):
    """Wikipedia answering with the saved pages; .asked holds the titles asked for."""
    asked = []

    def api(params, timeout=15):
        asked.append(params['titles'])
        name = 'list' if params['titles'] == W.LIST_PAGE else 'cards'
        return json.loads(read_fixture(f'wikipedia_ufc_{name}_2026-12-23.json'))
    monkeypatch.setattr(W, '_api', api)
    monkeypatch.setattr(W.time, 'sleep', lambda s: None)
    return asked


def stored():
    return json.loads(read_fixture('ufc_stored_2026-12-23.json'))


def card_of(fights, start):
    return [f for f in fights if f['event_name'].startswith(start)]


def pair(f):
    return (f['fighter1'], f['fighter2'])


# ---------------------------------------------------------------- reading

def test_reads_the_schedule_and_every_card(wiki):
    r = W.scrape_ufc_wikipedia(today=DAY)
    assert r['outcome'] == 'parsed' and r['counts'] == {'cards': 11, 'fights': 78}
    assert len(wiki) == 2                                    # the list, then all the cards at once
    by = {c['date']: c for c in r['cards']}
    assert (by['2027-03-20']['name'], by['2027-03-20']['venue'], by['2027-03-20']['location']) == \
        ('UFC Fight Night 302', 'The O2 Arena', 'London, England')
    # two rows share the arena's cell (rowspan)
    assert by['2027-03-06']['venue'] == by['2027-02-27']['venue'] == 'Meta Apex'
    assert by['2027-02-27']['location'] == 'Las Vegas, Nevada'
    # a card with no day yet (Almaty, "2027") is not on the schedule
    assert not any('Kazakhstan' in c['location'] for c in r['cards'])
    # the headliner comes from the text where there is no fight card yet
    c = by['2027-02-27']
    assert c['bouts'][c['main']]['fighter1'] == 'Rafael Fiziev'


def test_names_are_clean_and_a_fought_or_odd_bout_is_left_out():
    text = """==Fight card==
{{MMAevent}}
{{MMAevent card|Main card (Paramount+)}}
{{MMAevent bout
|Lightweight
|[[Ilia Topuria]] (c)
|vs.
|{{nowrap|[[Paddy Pimblett|Paddy Pimblett]]}}<ref name="x">a | b</ref>
|
|
|
|
}}
{{MMAevent bout|Flyweight|A Winner|def.|B Loser|KO|1|1:00|}}
{{MMAevent card|Preliminary card}}
{{MMAevent bout|Flyweight|José O'Neil Jr.|vs.|[[Li Jingliang (fighter)|Li Jingliang]]||||}}
{{MMAevent bout|Flyweight|http://spam.example|vs.|C D||||}}
==Announced bouts==
* Heavyweight bout: TBD vs. [[Tom Aspinall]]
"""
    got = W.parse_card(text)
    assert [(b['fighter1'], b['fighter2'], b['prelims']) for b in got['bouts']] == [
        ('Ilia Topuria', 'Paddy Pimblett', False), ("José O'Neil Jr.", 'Li Jingliang', True), ('Tom Aspinall', 'TBA', False)]
    assert got['main'] == 0 and got['unreadable'] == 1


@pytest.mark.parametrize('a,b,same', [
    ('Cam Nelson', 'Cameron Nelson', True), ('JooSang Yoo', 'Yoo Joo-sang', True),
    ('Diego Ferreira', 'Carlos Diego Ferreira', True), ('Michal Oleksiejczuk', 'Michał Oleksiejczuk', True),
    ('Nina Milošević', 'Nina Nikolija Milošević', True), ('Chris Ewert', 'Christopher Ewert', True),
    ('Daniel Rodriguez', 'Yair Rodríguez', False), ('Cezary Oleksiejczuk', 'Michał Oleksiejczuk', False),
    ('Bo Nickal', 'Meng Bo', False), ('TBA', 'TBA', False), ('Ty Miller', 'Trent Miller', False)])
def test_same_fighter_across_spellings(a, b, same):
    assert W.same_fighter(a, b) is W.same_fighter(b, a) is same


def test_a_page_without_the_table_is_layout_unknown(monkeypatch, data_dir):
    monkeypatch.setattr(W, '_api', lambda p, timeout=15: {'query': {'pages': [
        {'title': W.LIST_PAGE, 'revisions': [{'timestamp': 'x', 'slots': {'main': {'content': 'moved'}}}]}]}})
    assert W.scrape_ufc_wikipedia(today=DAY)['outcome'] == 'layout_unknown'


def test_a_refusal_is_retried_after_the_wait_then_reported(monkeypatch, data_dir):
    waits, calls = [], []

    def refuse(params, timeout=15):
        calls.append(1)
        raise W.WikiUnavailable('HTTP 429')
    monkeypatch.setattr(W, '_api', refuse)
    monkeypatch.setattr(W.time, 'sleep', waits.append)
    r = W.scrape_ufc_wikipedia(today=DAY)
    assert r['outcome'] == 'http_error' and 'HTTP 429' in r['diagnostics']['error']
    assert len(calls) == 3 and waits == [W.RETRY_AFTER_S] * 2


# ---------------------------------------------------------------- merging

def test_the_real_day(wiki):
    """Every stored bout keeps its time, spelling and event name; what is new is added without a time."""
    before = stored()
    out, notes = W.merge(before, W.scrape_ufc_wikipedia(today=DAY)['cards'], as_of=ESPN_LAST, today=DAY)
    after = {pair(f): f for f in out}
    gone = [pair(f) for f in before if pair(f) not in after]
    assert gone == [('Jessica Andrade', 'Tina Black'), ('TBA', 'Opponent TBA')]
    for f in before:
        if pair(f) in after:
            g = after[pair(f)]
            assert {k: g.get(k) for k in ('date', 'time', 'event_name', 'card_type', 'venue', 'fighter1_image')} == \
                {k: f.get(k) for k in ('date', 'time', 'event_name', 'card_type', 'venue', 'fighter1_image')}
    # the new opponent stands in the old one's place, with her time
    new = after[('Jessica Andrade', 'Valesca Machado')]
    assert (new['date'], new['time'], new['card_type']) == ('2027-02-21', '00:00', 'Prelims')
    # an added bout has no time and is not on the main card of a card that has prelims
    added = after[('Tai Tuivasa', 'Jhonata Diniz')]
    assert (added['time'], added['card_type'], added['date']) == (None, 'Prelims', '2027-02-06')
    # ESPN's word is later than the article's "Ty Miller vs. TBD"
    assert ('Ty Miller', 'Christopher Alvidrez') in after
    # a card that was TBA gets its main event; its placeholder time is an estimate
    vegas = card_of(out, 'UFC Fight Night: Vegas')
    assert pair(vegas[0]) == ('Rafael Fiziev', 'Esteban Ribovics') and len(vegas) == 5
    assert vegas[0]['time_estimated'] and vegas[0]['time'] == '22:00'
    # new cards: no bouts, no time
    ufc338 = card_of(out, 'UFC 338')
    assert [(pair(f), f['date'], f['time']) for f in ufc338] == [(('TBA', 'TBA'), '2027-03-13', None)]
    assert len(out) == len(before) + 14
    keys = [fight_store._fight_key(f) for f in out]
    assert len(keys) == len(set(keys))


def test_a_second_run_changes_nothing(wiki):
    cards = W.scrape_ufc_wikipedia(today=DAY)['cards']
    once, _ = W.merge(stored(), cards, as_of=ESPN_LAST, today=DAY)
    twice, notes = W.merge(once, cards, as_of=ESPN_LAST, today=DAY)
    assert twice == once and notes == []


def _card(bouts, main=0, revised='2026-12-22T00:00:00Z', **kw):
    c = {'name': 'UFC 400: Alpha vs. Bravo', 'page': 'UFC 400', 'date': '2027-01-30', 'venue': 'Arena', 'location': 'City',
         'revised': revised, 'main': main, 'bouts': [{'fighter1': a, 'fighter2': b, 'prelims': False} for a, b in bouts]}
    return dict(c, **kw)


def _have(*bouts, **kw):
    return [dict({'fighter1': a, 'fighter2': b, 'date': '2027-01-31', 'time': '02:00', 'venue': 'Arena', 'location': 'City',
                  'sport': 'UFC', 'event_name': 'UFC 400: Alpha vs. Bravo', 'card_type': 'Main Card', 'bout_order': i}, **kw)
            for i, (a, b) in enumerate(bouts)]


FOUR = [('Al Alpha', 'Bo Bravo'), ('Cy Charlie', 'Di Delta'), ('Ed Echo', 'Flo Foxtrot'), ('Gus Golf', 'Hal Hotel')]


def test_not_listed_is_not_cancelled_unless_it_was_listed():
    have = _have(*FOUR)
    out, _ = W.merge(have, [_card(FOUR[:3])], as_of=ESPN_LAST, today=DAY)
    assert pair(out[3]) == FOUR[3]                           # Wikipedia never had it: it stays
    out, _ = W.merge(have, [_card(FOUR)], as_of=ESPN_LAST, today=DAY)
    out, notes = W.merge(out, [_card(FOUR[:3])], as_of=ESPN_LAST, today=DAY)
    assert len(out) == 3 and 'off the card' in notes[0]      # it had it and took it off


def test_the_later_word_wins_on_an_opponent():
    change = [FOUR[0], ('Cy Charlie', 'India Indigo')] + FOUR[2:]
    old = W.merge(_have(*FOUR), [_card(change, revised='2026-12-19T00:00:00Z')], as_of=ESPN_LAST, today=DAY)[0]
    new = W.merge(_have(*FOUR), [_card(change)], as_of=ESPN_LAST, today=DAY)[0]
    assert pair(old[1]) == FOUR[1] and pair(new[1]) == change[1] and new[1]['time'] == '02:00'
    assert len(old) == len(new) == 4


def test_a_blanked_article_changes_nothing():
    for bouts in ([], [('Joke Name', 'Other Joke')], FOUR[:1]):
        out, _ = W.merge(_have(*FOUR), [_card(bouts, main=0 if bouts else None)], as_of=ESPN_LAST, today=DAY)
        assert [pair(f) for f in out] == FOUR


def test_a_new_headliner_leads_the_card():
    bouts = [('Jo Juliet', 'Ki Kilo')] + FOUR[1:]
    out, _ = W.merge(_have(*FOUR), [_card(bouts)], as_of=ESPN_LAST, today=DAY)
    assert pair(out[0]) == ('Jo Juliet', 'Ki Kilo') and out[0]['time'] == '02:00'
    assert [f['bout_order'] for f in out] == list(range(len(out)))


def test_a_card_moved_to_another_day_loses_its_times():
    out, notes = W.merge(_have(*FOUR), [_card(FOUR, date='2027-02-13')], as_of=ESPN_LAST, today=DAY)
    assert {(f['date'], f['time']) for f in out} == {('2027-02-13', None)} and 'moved' in notes[0]


def test_a_card_from_wikipedia_alone_follows_it():
    out, _ = W.merge([], [_card([], main=None)], today=DAY)
    assert [pair(f) for f in out] == [('TBA', 'TBA')]
    out, _ = W.merge(out, [_card(FOUR, main=1)], today=DAY)
    assert [pair(f) for f in out] == [FOUR[1], FOUR[0], FOUR[2], FOUR[3]]
    out, notes = W.merge(out, [], today=DAY)
    assert out == [] and 'no longer listed' in notes[0]


def test_no_headliner_named_means_tba_first():
    out, _ = W.merge([], [_card(FOUR, main=None)], today=DAY)
    assert pair(out[0]) == ('TBA', 'TBA') and len(out) == 5


def test_past_fights_and_a_card_under_way_are_left_alone():
    past = _have(*FOUR, date='2026-12-22', event_name='UFC 400: Alpha vs. Bravo')
    today = _have(('Lee Lima', 'Mo Mike'), date='2026-12-23')
    out, _ = W.merge(past + today, [_card(FOUR[1:], date='2026-12-23')], as_of=ESPN_LAST, today=DAY)
    assert sorted(map(pair, out)) == sorted(FOUR + [('Lee Lima', 'Mo Mike')])


# ---------------------------------------------------------------- in the pipeline and on the pages

BOXING = [{'fighter1': f'Boxer{i} One', 'fighter2': f'Boxer{i} Two', 'date': '2027-01-09', 'time': '19:00', 'venue': f'Hall {i}',
           'location': 'Leeds', 'sport': 'Boxing', 'is_main_event': True, 'event_name': ''} for i in range(6)]


def scrape(monkeypatch, ufc, seed=None):
    if seed is not None:
        runs.write_json_atomic(A.CACHE_FILE, {'timestamp': datetime.now().isoformat(), 'fights': seed})
        runs.write_run('UFC', 'ok', 'parsed', fetched_at=ESPN_LAST)
    monkeypatch.setattr(pipeline, 'scrape_ufc_wikipedia', W.scrape_ufc_wikipedia)
    monkeypatch.setattr(pipeline, 'scrape_ufc_events', lambda: ufc)
    monkeypatch.setattr(pipeline, 'scrape_boxing_events', lambda: {'fights': [dict(b) for b in BOXING], 'outcome': 'parsed'})
    return pipeline._scrape_all_sources()


DOWN = {'fights': [], 'outcome': 'http_error'}


def test_espn_down_wikipedia_stands_in_and_health_still_says_espn_is_down(wiki, monkeypatch):
    out = scrape(monkeypatch, DOWN, seed=stored())
    assert card_of(out, 'UFC 338') and ('Tai Tuivasa', 'Jhonata Diniz') in map(pair, out)
    assert sum(1 for f in out if f['sport'] == 'Boxing') == 6
    h = A.app.test_client().get('/health')
    assert h.status_code == 503 and h.get_json()['ufc_backup']['status'] == 'ok'
    rec = runs.last_run('UFC-backup')
    assert len(rec['snapshots']) == 2 and rec['diagnostics']['changes']
    assert runs.last_ok_run('UFC')['fetched_at'] == ESPN_LAST
    import schedule_report
    assert schedule_report.load()['latest']['new']


def test_both_down_the_stored_cards_stay(monkeypatch, data_dir):
    monkeypatch.setattr(W, '_api', lambda *a, **k: (_ for _ in ()).throw(W.WikiUnavailable('HTTP 429')))
    monkeypatch.setattr(W.time, 'sleep', lambda s: None)
    out = scrape(monkeypatch, DOWN, seed=stored())
    assert sorted(pair(f) for f in out if f['sport'] == 'UFC') == sorted(map(pair, stored()))
    assert runs.last_run('UFC-backup')['status'] == 'failed'


def test_espn_answering_means_wikipedia_is_not_asked(wiki, monkeypatch):
    out = scrape(monkeypatch, {'fights': stored(), 'outcome': 'parsed'}, seed=stored())
    assert wiki == [] and not any(f.get('wiki_page') for f in out)
    assert 'ufc_backup' not in A.app.test_client().get('/health').get_json()


def test_espn_coming_back_takes_over_again(wiki, monkeypatch):
    scrape(monkeypatch, DOWN, seed=stored())
    out = scrape(monkeypatch, {'fights': stored(), 'outcome': 'parsed'})
    assert not any(f.get('wiki_page') for f in out)
    assert 'UFC card data' not in A.app.test_client().get('/ufc').get_data(as_text=True)


def test_pages_with_the_backup(wiki, monkeypatch):
    scrape(monkeypatch, DOWN, seed=stored())
    c = A.app.test_client()
    ufc = c.get('/ufc').get_data(as_text=True)
    assert 'UFC card data: <a href="https://en.wikipedia.org/wiki/List_of_UFC_events"' in ufc
    assert 'UFC 338' in ufc and 'Time TBA' in ufc
    assert 'UFC card data' not in c.get('/boxing').get_data(as_text=True)
    page = c.get('/event/ufc-337-strickland-vs.-imavov-2-2027-02-21')
    html = page.get_data(as_text=True)
    assert page.status_code == 200 and 'https://en.wikipedia.org/wiki/UFC_337"' in html and 'Machado' in html
    # a card with nobody on it is not for search engines; the feeds and the sitemap still build
    empty = c.get('/event/ufc-338-2027-03-13')
    assert empty.status_code == 200 and 'noindex' in empty.get_data(as_text=True)
    assert 'No fights have been announced yet.' in empty.get_data(as_text=True)
    assert 'ufc-338-2027' not in c.get('/sitemap.xml').get_data(as_text=True)
    for path in ('/', '/results', '/calendar/ufc.ics', '/calendar/all.ics', '/llms.txt'):
        assert c.get(path).status_code in (200, 404), path
    assert c.get('/calendar/ufc.ics').status_code == 200


def test_a_bout_without_a_time_does_not_end_a_checked_time(wiki, monkeypatch):
    """The report of 23 December said Sydney's checked times no longer applied, because of one added bout."""
    import schedule_report
    out = scrape(monkeypatch, DOWN, seed=stored())
    sydney = card_of(out, 'UFC Fight Night: Salkilld')
    assert any(f['time'] is None for f in sydney) and any(f.get('source_start') for f in sydney)
    report = schedule_report.load()['latest']
    fix = next(x for x in report['fixes'] if 'Salkilld' in x['card'])
    assert (fix['state'], fix['source_says']) == ('applied', [])
    assert not [x for x in report['look'] if 'no longer applies' in x['text']]
    # another time from the source still ends it
    for f in sydney:
        if f.get('source_start'):
            f.pop('source_start')
            f['date'], f['time'] = '2027-02-06', '20:00'
    fix = next(x for x in schedule_report._correction_states(out, fight_store.load_time_corrections(), '2026-12-23')
               if 'Salkilld' in x['card'])
    assert (fix['state'], fix['source_says']) == ('not applied', ['2027-02-06 20:00'])
