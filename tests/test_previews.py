"""Grounded previews: written from our stored facts, checked before showing."""
import pytest
import json
import time

import seo
import time_machine

import app as A
import preview_service
import profile_store
import previews as P


def _profile(name, wins, losses, ko, age, height_cm, reach_in, fights, draws=0):
    return {'name': name, 'profile': {
        'has_tape': True, 'record': {'wins': wins, 'losses': losses, 'draws': draws, 'ko_wins': ko, 'total': wins + losses + draws},
        'age': age, 'height_text': f'{height_cm} cm', 'height_cm': height_cm, 'reach_text': f'{reach_in} in', 'reach_in': reach_in,
        'stance': 'Orthodox', 'birthplace': 'London, England', 'fights': fights,
        'url': 'https://en.wikipedia.org/wiki/' + name.replace(' ', '_')}}


PROFILES = {
    'daniel dubois': _profile('Daniel Dubois', 23, 3, 22, 29, 196, 78, [
        {'date': '2026-05-09', 'result': 'Win', 'opponent': 'Fabio Wardley', 'method': 'TKO', 'round': '11', 'notes': 'Won WBO heavyweight title'},
        {'date': '2025-07-19', 'result': 'Loss', 'opponent': 'Oleksandr Usyk', 'method': 'KO', 'round': '5', 'notes': 'Lost IBF heavyweight title'}]),
    'fabio wardley': _profile('Fabio Wardley', 20, 1, 19, 31, 196, 78, [
        {'date': '2026-05-09', 'result': 'Loss', 'opponent': 'Daniel Dubois', 'method': 'TKO', 'round': '11', 'notes': 'Lost WBO heavyweight title'},
        {'date': '2025-10-25', 'result': 'Win', 'opponent': 'Joseph Parker', 'method': 'TKO', 'round': '11', 'notes': 'Won WBO interim heavyweight title'}], draws=1),
}
GOOD = {'context': 'Rematch: Dubois stopped Wardley in round 11 in May to take the WBO title',
        'fighter1_edge': ['Stopped Wardley in their first fight', '22 of 23 wins by stoppage'],
        'fighter2_edge': ['19 of 20 wins by stoppage', 'Stopped Joseph Parker in round 11'],
        'what_to_watch': 'The first fight ended in round 11. Watch whether Wardley changes anything early.'}


def _facts():
    return P.build_facts('Daniel Dubois', 'Fabio Wardley', 'Boxing', 'Title Heavyweight', True,
                         PROFILES, A._tape, A._profile_key)


def test_facts_include_tape_recent_fights_and_earlier_meeting():
    facts, sources = _facts()
    assert facts['fighter1']['record'] == '23-3' and facts['fighter2']['record'] == '20-1-1'
    assert facts['fighter1']['current_champion'] is True and facts['fighter2']['current_champion'] is False
    assert facts['previous_meetings'] == [{'date': '2026-05-09', 'result': 'Daniel Dubois won', 'method': 'TKO',
                                           'round': '11', 'notes': 'Won WBO heavyweight title'}]
    assert [s['name'] for s in sources] == ['Daniel Dubois', 'Fabio Wardley']


def test_good_preview_passes():
    assert P.check(GOOD, _facts()[0]) == []


def test_unsupported_reach_and_size_are_rejected():
    bad = dict(GOOD, fighter2_edge=['Size and reach advantage in the division', '19 of 20 wins by stoppage'])
    probs = P.check(bad, _facts()[0])
    assert any('reach edge' in p for p in probs) and any('height/size edge' in p for p in probs)


def test_youth_edge_must_match_ages():
    assert P.check(dict(GOOD, fighter1_edge=['Youth advantage at 29', '22 of 23 wins by stoppage']), _facts()[0]) == []
    probs = P.check(dict(GOOD, fighter2_edge=['Younger and fresher', '19 of 20 wins by stoppage']), _facts()[0])
    assert any('age edge' in p for p in probs)


def test_numbers_must_come_from_the_facts():
    probs = P.check(dict(GOOD, fighter1_edge=['24 knockouts in his career', '22 of 23 wins by stoppage']), _facts()[0])
    assert any('number 24' in p for p in probs)


def test_missing_rematch_is_rejected_and_against_is_not_again():
    bad = dict(GOOD, context='Dubois defends his title against Wardley', fighter1_edge=['22 of 23 wins by stoppage'],
               what_to_watch='Watch the middle rounds.')
    assert 'it is a rematch but the preview does not say so' in P.check(bad, _facts()[0])


def test_unbeaten_and_former_champion_are_checked():
    probs = P.check(dict(GOOD, fighter2_edge=['Unbeaten puncher', '19 of 20 wins by stoppage']), _facts()[0])
    assert any('called unbeaten' in p for p in probs)
    probs = P.check(dict(GOOD, context='Rematch: Wardley faces the former champion Dubois again'), _facts()[0])
    assert any('former champion' in p for p in probs)


def test_no_record_means_no_edges():
    facts, _ = P.build_facts('Daniel Dubois', 'Nobody Known', 'Boxing', None, False, PROFILES, A._tape, A._profile_key)
    bad = {'context': 'Dubois returns', 'fighter1_edge': ['22 of 23 wins by stoppage'],
           'fighter2_edge': ['Dangerous puncher'], 'what_to_watch': 'Watch the early rounds.'}
    assert any('no record' in p for p in P.check(bad, facts))


def test_parse_handles_code_fences_and_bad_json():
    assert P.parse('```json\n' + json.dumps(GOOD) + '\n```')['context'] == GOOD['context']
    assert P.parse('not json') is None


# ── generation, caching, display ────────────────────────────────────────────

def _setup(monkeypatch, replies):
    calls = []
    A._runs.write_json_atomic(A.data_path('fight_previews.json'), {})   # seeded at import; start empty
    monkeypatch.setattr(profile_store, 'load_profiles', lambda: PROFILES)
    monkeypatch.setattr(preview_service, 'ANTHROPIC_API_KEY', 'test-key')

    def fake(prompt):
        calls.append(prompt)
        return replies.pop(0) if replies else None
    monkeypatch.setattr(preview_service, '_call_preview_model', fake)
    return calls


def _get(wait=True):
    return A.get_or_generate_preview(A.boxing_preview_id('Daniel Dubois', 'Fabio Wardley', '2026-10-17'),
                                     'Daniel Dubois', 'Fabio Wardley', 'Boxing', True, 'Title Heavyweight', wait=wait)


def test_good_preview_is_stored_and_reused(data_dir, monkeypatch):
    calls = _setup(monkeypatch, [json.dumps(GOOD)])
    e = _get()
    assert e['ok'] and e['grounded'] and e['parsed']['context'] == GOOD['context']
    assert 'previous_meetings' in calls[0] and 'Do not use anything you remember' in calls[0]
    assert _get()['parsed'] == e['parsed'] and len(calls) == 1, 'cached, no second call'


def test_bad_preview_is_retried_then_hidden(data_dir, monkeypatch):
    bad = dict(GOOD, fighter2_edge=['Size and reach advantage', '19 of 20 wins by stoppage'])
    calls = _setup(monkeypatch, [json.dumps(bad), json.dumps(bad)])
    assert _get() is None
    assert len(calls) == 2 and 'rejected for these reasons' in calls[1]
    stored = A.load_previews()[A.boxing_preview_id('Daniel Dubois', 'Fabio Wardley', '2026-10-17')]
    assert stored['ok'] is False and stored['problems']
    assert _get() is None and len(calls) == 2, 'not retried until the facts change'


def test_retry_can_fix_it(data_dir, monkeypatch):
    bad = dict(GOOD, fighter2_edge=['Size and reach advantage', '19 of 20 wins by stoppage'])
    _setup(monkeypatch, [json.dumps(bad), json.dumps(GOOD)])
    assert _get()['ok']


def test_old_ungrounded_preview_is_not_shown(data_dir, monkeypatch):
    pid = A.boxing_preview_id('Daniel Dubois', 'Fabio Wardley', '2026-10-17')
    A.save_preview(pid, {'text': '{}', 'parsed': {'context': 'Made up'}, 'generated_at': '2026-01-01T00:00:00'})
    calls = _setup(monkeypatch, [json.dumps(GOOD)])
    assert _get()['parsed']['context'] == GOOD['context'] and len(calls) == 1


def test_new_facts_regenerate(data_dir, monkeypatch):
    calls = _setup(monkeypatch, [json.dumps(GOOD), json.dumps(GOOD)])
    _get()
    changed = json.loads(json.dumps(PROFILES))
    changed['daniel dubois']['profile']['age'] = 30          # e.g. a birthday, or a new fight result
    monkeypatch.setattr(profile_store, 'load_profiles', lambda: changed)
    _get()
    assert len(calls) == 2 and '"age": 30' in calls[1]


def test_no_records_no_call(data_dir, monkeypatch):
    calls = _setup(monkeypatch, [json.dumps(GOOD)])
    assert A.get_or_generate_preview('x', 'Nobody One', 'Nobody Two', 'Boxing', False, wait=True) is None
    assert calls == []


def test_pages_never_wait_on_the_model(data_dir, monkeypatch):
    calls = _setup(monkeypatch, [json.dumps(GOOD)])
    assert _get(wait=False) is None          # made in the background
    pid = A.boxing_preview_id('Daniel Dubois', 'Fabio Wardley', '2026-10-17')
    for _ in range(50):
        if pid in A.load_previews():
            break
        time.sleep(0.05)
    assert _get(wait=False)['ok'] and len(calls) == 1


def test_panel_shows_ai_label_and_sources():
    with A.app.app_context():
        t = A.app.jinja_env.from_string("{% from '_fight.html' import preview_panel %}{{ preview_panel(ev) }}")
        html = t.render(ev={'main_event': {'fighter1': 'Daniel Dubois', 'fighter2': 'Fabio Wardley'},
                            'preview': {'parsed': GOOD, 'sources': [{'name': 'Daniel Dubois', 'url': 'https://en.wikipedia.org/wiki/Daniel_Dubois'}]}})
    assert '<span class="ai-tag">AI summary</span>' in html
    assert 'Based on Wikipedia records: <a href="https://en.wikipedia.org/wiki/Daniel_Dubois"' in html


def test_startup_script_uses_the_page_preview_id():
    src = open('generate_previews.py').read()
    assert 'boxing_preview_id(' in src and 'wait=True' in src


def test_the_fight_itself_never_leaks_into_its_preview():
    """After the fight, Wikipedia lists it; facts only use fights before the date."""
    later = json.loads(json.dumps(PROFILES))
    later['daniel dubois']['profile']['fights'].insert(0, {'date': '2026-10-17', 'result': 'Win', 'opponent': 'Fabio Wardley',
                                                            'method': 'KO', 'round': '3', 'notes': 'Retained WBO heavyweight title'})
    facts, _ = P.build_facts('Daniel Dubois', 'Fabio Wardley', 'Boxing', None, True, later, A._tape, A._profile_key, before='2026-10-17')
    assert [m['date'] for m in facts['previous_meetings']] == ['2026-05-09']
    assert all(f['date'] < '2026-10-17' for f in facts['fighter1']['recent_fights'])


def test_finished_fight_keeps_its_preview(data_dir, monkeypatch):
    calls = _setup(monkeypatch, [json.dumps(GOOD)])
    pid = A.boxing_preview_id('Daniel Dubois', 'Fabio Wardley', '2026-09-01')
    A.save_preview(pid, {'grounded': True, 'ok': True, 'parsed': GOOD, 'facts_hash': 'old'})
    e = A.get_or_generate_preview(pid, 'Daniel Dubois', 'Fabio Wardley', 'Boxing', True, wait=True, fight_date='2026-09-01')
    assert e['parsed'] == GOOD and calls == []
    assert A.get_or_generate_preview('other', 'Daniel Dubois', 'Fabio Wardley', 'Boxing', True, wait=True,
                                     fight_date='2026-09-01') is None and calls == []


# ── misses found in the first live batch (2026-10-06) ───────────────────────

REACH = {'ciryl gane': _profile('Ciryl Gane', 14, 2, 9, 36, 196, 81, []),
         'josh hokit': _profile('Josh Hokit', 10, 0, 6, 28, 185, 73, [])}


def _reach_facts():
    return P.build_facts('Josh Hokit', 'Ciryl Gane', 'UFC', None, False, REACH, A._tape, A._profile_key)[0]


def test_wrong_difference_is_rejected_even_spelled_out():
    base = {'context': 'Unbeaten Hokit meets Gane', 'fighter1_edge': ['Perfect 10-0 record with 6 knockout wins'],
            'what_to_watch': 'Watch whether Hokit can close the distance.'}
    bad = dict(base, fighter2_edge=['Four-inch reach advantage at 81 inches versus 73'])
    assert any('4-inch reach difference is wrong' in p for p in P.check(bad, _reach_facts()))
    good = dict(base, fighter2_edge=['Eight-inch reach advantage at 81 inches versus 73'])
    assert P.check(good, _reach_facts()) == []
    assert P.check(dict(good, what_to_watch='Watch the first three rounds and round 2.'), _reach_facts()) == []


def test_title_wins_are_not_title_defenses():
    prof = {'alexander volkanovski': _profile('Alexander Volkanovski', 28, 4, 13, 38, 168, 71, [
        {'date': '2026-02-01', 'result': 'Win', 'opponent': 'Diego Lopes', 'method': 'Decision', 'round': '5',
         'notes': 'Defended the UFC Featherweight Championship. Tied the record for the most UFC Featherweight title wins (8).'}]),
        'movsar evloev': _profile('Movsar Evloev', 20, 0, 3, 32, 170, 72, [])}
    facts = P.build_facts('Alexander Volkanovski', 'Movsar Evloev', 'UFC', None, True, prof, A._tape, A._profile_key)[0]
    base = {'context': 'Champion Volkanovski faces unbeaten Evloev', 'fighter2_edge': ['Perfect 20-0 record'],
            'what_to_watch': 'Watch whether this goes five rounds.'}
    assert any('defenses' in p for p in P.check(dict(base, fighter1_edge=['8 UFC Featherweight title defenses']), facts))
    assert P.check(dict(base, fighter1_edge=['Record 8 UFC Featherweight title wins']), facts) == []


def test_check_version_is_part_of_the_hash():
    f = _facts()[0]
    h = P.facts_hash(f)
    P.CHECK_VERSION += 1
    try:
        assert P.facts_hash(f) != h
    finally:
        P.CHECK_VERSION -= 1


def test_numbers_are_tied_to_their_own_words():
    prof = {'renato moicano': _profile('Renato Moicano', 21, 7, 5, 37, 180, 72, []),
            'tom nolan': _profile('Tom Nolan', 11, 1, 6, 25, 185, 73, [])}
    facts = P.build_facts('Renato Moicano', 'Tom Nolan', 'UFC', None, False, prof, A._tape, A._profile_key)[0]
    base = {'context': 'Veteran Moicano meets Nolan', 'fighter1_edge': ['21 wins in a 21-7 record'],
            'what_to_watch': 'Watch the first round.'}
    assert P.check(dict(base, fighter2_edge=['Taller by 2 inches with one-inch reach advantage']), facts) == []
    assert P.check(dict(base, fighter2_edge=['12 years younger at 25 years old']), facts) == []
    assert any('age gap' in p for p in P.check(dict(base, fighter2_edge=['Ten years younger at 25 years old']), facts))


def test_recent_means_one_of_the_last_two_fights():
    fights = [{'date': d, 'result': 'Win', 'opponent': o, 'method': 'KO', 'round': '1'} for d, o in
              (('2026-06-01', 'Alpha One'), ('2026-01-01', 'Beta Two'), ('2025-06-01', 'Colby Covington'))]
    prof = {'joaquin buckley': _profile('Joaquin Buckley', 21, 7, 15, 32, 178, 76, fights),
            'mike malott': _profile('Mike Malott', 14, 2, 6, 34, 185, 75, [])}
    facts = P.build_facts('Joaquin Buckley', 'Mike Malott', 'UFC', None, False, prof, A._tape, A._profile_key)[0]
    base = {'context': 'Buckley meets Malott', 'fighter2_edge': ['14 wins in a 14-2 record'], 'what_to_watch': 'Watch the first round.'}
    assert any('called recent' in p for p in P.check(dict(base, fighter1_edge=['Recent TKO win over Colby Covington']), facts))
    assert P.check(dict(base, fighter1_edge=['Recent KO win over Beta Two']), facts) == []


def test_no_claims_about_a_fighter_without_record():
    facts = P.build_facts('Daniel Dubois', 'Jiri Unknown', 'UFC', None, False, PROFILES, A._tape, A._profile_key)[0]
    base = {'context': 'Dubois returns', 'fighter1_edge': ['22 of 23 wins by stoppage']}
    assert any('no record' in p for p in P.check(dict(base, what_to_watch="Unknown's knockout power (28 KO wins) is the threat."), facts))
    assert P.check(dict(base, what_to_watch="Unknown's record is unavailable, so watch Dubois's start."), facts) == []


# ---- who holds the title (MISTAKES.md 2026-12-26: Alimkhanuly v Bank, a vacant title one class up)

def _title_facts(notes, weight_class='Title Super Middleweight'):
    profiles = {'al alder': {'profile': {'fights': [{'date': '2025-04-05', 'result': 'Win', 'opponent': 'X Y', 'notes': notes}]}},
                'bo birch': {'profile': {'fights': [{'date': '2026-07-25', 'result': 'Win', 'opponent': 'Z W', 'notes': None}]}}}
    tape = {'record': '17-0', 'wins': 17, 'losses': 0, 'ko_wins': 12, 'age': 33}
    return P.build_facts('Al Alder', 'Bo Birch', 'Boxing', weight_class, True, profiles, lambda e: tape, str.lower)[0]


@pytest.mark.parametrize('notes,weight_class,champion', [
    ('Retained WBO and IBF middleweight titles', 'Title Super Middleweight', False),
    ('Retained WBO and IBF middleweight titles', 'Title Middleweight', True),
    ('Won vacant WBA light-middleweight title', 'Title Super Welterweight', True),
    ('Retained WBA (Super) heavyweight title', 'Title Heavyweight', True),
    ('Retained WBA light-heavyweight title', 'Title Heavyweight', False),
    ('Won WBA featherweight title . Later stripped of the title after missing weight', 'Title Featherweight', False),
    ('Defended the UFC Heavyweight Championship .', '', True)])
def test_champion_means_at_this_weight_and_still(notes, weight_class, champion):
    assert _title_facts(notes, weight_class)['fighter1']['current_champion'] is champion


def test_the_horsens_preview_is_rejected():
    facts = _title_facts('Retained WBO and IBF middleweight titles')
    ok = {'context': 'Both unbeaten fighters meet with a super middleweight title at stake.',
          'fighter1_edge': ['Former middleweight champion Alder won 12 of 17 by knockout'], 'fighter2_edge': ['Unbeaten in 17 fights'],
          'what_to_watch': 'Whether the knockout record holds at the new weight.'}
    assert P.check(ok, facts) == []
    for bad in ({'context': 'Champion Alder defends super middleweight title against undefeated challenger Birch.'},
                {'fighter1_edge': ['Current champion with recent title defenses']},
                {'what_to_watch': "Alder's stance against the undefeated challenger Birch."},
                {'context': 'Alder defends his titles again.'}):
        assert any('does not hold' in p or 'holds or defends' in p for p in P.check(dict(ok, **bad), facts)), bad
    champ = _title_facts('Retained WBO super middleweight title')
    assert P.check(dict(ok, context='Champion Alder defends the title against challenger Birch.'), champ) == []
    assert P.check(dict(ok, fighter2_edge=['Current champion at the weight']), champ)      # the other fighter is not


def test_a_stored_preview_stays_up_until_its_replacement_is_written(data_dir, monkeypatch):
    """26 Dec 2026: a stricter check hid every upcoming preview while the model did not answer."""
    calls = _setup(monkeypatch, [json.dumps(GOOD)])
    _get()
    monkeypatch.setattr(P, 'CHECK_VERSION', P.CHECK_VERSION + 1)
    assert _get()['parsed'] == GOOD and len(calls) == 2, 'the model was asked and did not answer'
    assert _get(wait=False)['parsed'] == GOOD
    monkeypatch.setattr(preview_service, 'ANTHROPIC_API_KEY', '')
    assert _get()['parsed'] == GOOD


def test_a_stored_preview_that_fails_the_new_check_goes_at_once(data_dir, monkeypatch):
    _setup(monkeypatch, [json.dumps(GOOD)])
    _get()
    monkeypatch.setattr(P, 'CHECK_VERSION', P.CHECK_VERSION + 1)
    monkeypatch.setattr(P, 'check', lambda parsed, facts: ['no longer true'])
    assert _get() is None
    assert _get(wait=False) is None


def test_the_last_error_of_the_model_can_be_read(data_dir, monkeypatch):
    class Reply:
        def __init__(self, code, body):
            self.status_code, self.body = code, body

        def json(self):
            return self.body
    real = preview_service._call_preview_model
    _setup(monkeypatch, [])
    monkeypatch.setattr(preview_service, '_call_preview_model', real)
    monkeypatch.setattr(preview_service.requests, 'post', lambda *a, **k: Reply(
        400, {'error': {'type': 'invalid_request_error', 'message': 'credit balance is too low'}}))
    assert _get() is None
    s = preview_service.status()
    assert s['last_error']['error'] == '400 invalid_request_error: credit balance is too low'
    assert s['key_set'] is True and 'test-key' not in json.dumps(s) and s['upcoming'] == {}
    monkeypatch.setattr(preview_service.requests, 'post', lambda *a, **k: Reply(
        200, {'content': [{'text': json.dumps(GOOD)}]}))
    assert _get()['ok']
    s = preview_service.status()
    assert s['last_ok_at'] and [v['ok'] for v in s['upcoming'].values()] == [True]


def test_previews_are_off_from_a_day(data_dir, monkeypatch):
    calls = _setup(monkeypatch, [json.dumps(GOOD)])
    args = ('p', 'Daniel Dubois', 'Fabio Wardley', 'Boxing', True, 'Title Heavyweight')
    monkeypatch.setattr(preview_service, 'PREVIEWS_OFF_FROM', None)
    assert A.get_or_generate_preview(*args, wait=True, fight_date='2026-10-17')['ok']       # stored while on
    monkeypatch.setattr(preview_service, 'PREVIEWS_OFF_FROM', '2026-10-17')
    for clock in ('2026-10-02', '2026-10-20'):          # not before the fight, and not once it is over
        with time_machine.travel(clock + 'T12:00:00Z'):
            assert A.get_or_generate_preview(*args, wait=True, fight_date='2026-10-17') is None
            assert A.get_or_generate_preview('new', *args[1:], wait=True, fight_date='2026-10-24') is None
    assert len(calls) == 1, 'the model is not asked while previews are off'
    entry = A.load_previews()['p']
    assert not seo.page_worth_indexing({'date': '2026-10-17'}, 0, entry), 'and it cannot hold a page in the sitemap'
    monkeypatch.setattr(preview_service, 'PREVIEWS_OFF_FROM', '2026-10-18')
    with time_machine.travel('2026-10-20T12:00:00Z'):
        assert A.get_or_generate_preview(*args, wait=True, fight_date='2026-10-17')['ok'], 'an earlier fight keeps its own'


def test_the_live_switch_and_the_homepage(client):
    assert preview_service.PREVIEWS_OFF_FROM == '2026-12-26'
    assert 'AI-powered' not in client.get('/').get_data(as_text=True)
