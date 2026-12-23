"""
The UFC schedule from Wikipedia: the backup for when ESPN does not answer.

Two requests to the MediaWiki API: "List of UFC events" (its "Scheduled events"
table gives each card's name, day, arena and city), then every listed card's own
article in one query (its bouts). Wikipedia gives no start times, so a card from
here alone has none.

    result = scrape_ufc_wikipedia()                        # {'cards', 'outcome', ...}
    fights, notes = merge(stored_fights, result['cards'], as_of=...)

`merge` lays the cards over the fights the site already has, which keep their
start times, their spelling and their event's name (its address is made of it).
What it does with a difference is written at `merge`.

Text on Wikipedia is CC BY-SA: every bout read here carries `wiki_page`, the
article it came from, and the UFC pages credit it.
"""

import json
import re
import time
from datetime import date, datetime, timedelta

from .fighter_profiles import WikiUnavailable, _api, _loose, _norm, _FOLD

LIST_PAGE = 'List of UFC events'
DAYS_AHEAD = 184          # as far as the ESPN scrape looks (six months)
RETRY_AFTER_S = 16        # Wikipedia's own "retry-after" on a 429 is 15 seconds
MAX_BOUTS = 20            # more than any card has: a page past it is damaged

_MONTHS = {m: i + 1 for i, m in enumerate(
    ('jan', 'feb', 'mar', 'apr', 'may', 'jun', 'jul', 'aug', 'sep', 'oct', 'nov', 'dec'))}
_TBA = ('', 'tba', 'tbd', 'opponent tba', 'to be announced', 'to be determined')


# ---------------------------------------------------------------- wikitext

def _strip_refs(w):
    w = re.sub(r'<!--.*?-->', '', w or '', flags=re.S)
    w = re.sub(r'<ref[^>]*/>', '', w)
    return re.sub(r'<ref.*?</ref>', '', w, flags=re.S)


def plain(w):
    """Wikitext without references, links, small templates and tags. The
    MMAevent templates (the fight card) are left in place."""
    w = _strip_refs(w)
    w = re.sub(r'\[\[(?:File|Image):[^\]]*\]\]', '', w)
    w = re.sub(r'\[\[(?:[^|\]]*\|)?([^\]]*)\]\]', r'\1', w)
    for _ in range(4):                       # innermost first
        w, n = re.subn(r'\{\{(?!\s*MMAevent)([^{}]*)\}\}', _small_template, w)
        if not n:
            break
    w = re.sub(r"'{2,}", '', w)
    w = re.sub(r'<[^>]+>', '', w)
    return w.replace('&nbsp;', ' ').replace('\u00a0', ' ').replace('&amp;', '&')


def _small_template(m):
    parts = m.group(1).split('|')
    return parts[-1] if parts[0].strip().lower() in ('nowrap', 'nobr', 'small', 'nobold') and len(parts) > 1 else ''


def _day(cell):
    """'{{dts|2027|Mar|28}}', '{{dts|March 28, 2027}}' or plain text -> ISO day,
    or None when no exact day is given ('{{dts|2027}}')."""
    t = re.sub(r'\{\{\s*[\w ]+\|', '', _strip_refs(cell)).replace('}}', ' ')
    m = re.search(r'\b(20\d\d)\s*[|-]\s*(\w+)\s*[|-]\s*(\d{1,2})\b', t)
    if m:
        y, mo, d = m.groups()
    else:
        m = re.search(r'\b([A-Za-z]{3,9})\.? (\d{1,2}),? (20\d\d)\b', t)
        if m:
            mo, d, y = m.groups()
        else:
            m = re.search(r'\b(\d{1,2}) ([A-Za-z]{3,9}),? (20\d\d)\b', t)
            if not m:
                return None
            d, mo, y = m.groups()
    mo = int(mo) if mo.isdigit() else _MONTHS.get(mo[:3].lower())
    try:
        return date(int(y), mo, int(d)).isoformat()
    except (TypeError, ValueError):
        return None


def parse_schedule(wikitext):
    """The "Scheduled events" table as [{'name', 'page', 'date', 'venue',
    'location'}]; a row with no exact day is left out."""
    m = re.search(r'\{\|[^\n]*id="?Scheduled[ _]events.*?\n\|\}', wikitext or '', re.S | re.I) \
        or re.search(r'==\s*Scheduled events\s*==.*?(\{\|.*?\n\|\})', wikitext or '', re.S | re.I)
    if not m:
        return None
    out, spans = [], {}
    for row in re.split(r'\n\|-[^\n]*', _strip_refs(m.group(0)))[1:]:
        cells = []
        for line in row.split('\n'):
            if line.startswith('|') and not line.startswith('|}'):
                cells += [c for c in re.split(r'\|\|', line[1:])]
            elif cells and line.strip() and not line.startswith(('|}', '!')):
                cells[-1] += ' ' + line
        got, col = [], 0
        while cells or spans.get(col, (0,))[0]:
            left, value = spans.get(col, (0, ''))
            if left:
                spans[col] = (left - 1, value)
            else:
                value = cells.pop(0)
                a = re.match(r'\s*((?:[\w-]+\s*=\s*"?[^"|\[{]*"?\s*)+)\|(?!\|)(.*)', value, re.S)
                if a:
                    value = a.group(2)
                    n = re.search(r'rowspan\s*=\s*"?(\d+)', a.group(1))
                    if n:
                        spans[col] = (int(n.group(1)) - 1, value)
            got.append(value)
            col += 1
        if len(got) < 4:
            continue
        link = re.search(r'\[\[([^|\]#]+)', got[0])
        name, day = re.sub(r'\s+', ' ', plain(got[0])).strip(), _day(got[1])
        if not day or not name.upper().startswith('UFC') or len(name) > 90:
            continue
        venue, place = (re.sub(r'\s+', ' ', plain(c)).strip(' ,') for c in got[2:4])
        out.append({'name': name, 'page': link.group(1).strip() if link else None, 'date': day,
                    'venue': venue or 'TBA', 'location': re.sub(r',\s*U\.S\.$', '', place) or venue or 'TBA'})
    return out


def _name(s):
    """A fighter's name as the page gives it, '' for a missing opponent, None
    when it does not read as a name."""
    s = re.sub(r'\([^)]*\)', ' ', s)                       # (c), (ic), a disambiguation
    s = re.sub(r'\s+', ' ', s).strip(' .,;:*')
    if s.lower() in _TBA:
        return ''
    if len(s) > 45 or not re.fullmatch(r"[^\W\d_][\w .'’`\-]*", s):
        return None
    return s + ('.' if re.search(r' (Jr|Sr)$', s) else '')


def parse_card(wikitext):
    """One card's article -> {'bouts': [{'fighter1', 'fighter2', 'prelims'}],
    'main': index or None}. Bouts come from the fight card's table, then from
    the "Announced bouts" list. The main event is the bout the article says
    headlines it, or else the table's first."""
    text = plain(wikitext)
    bouts, prelims, table = [], False, 0
    for m in re.finditer(r'\{\{\s*MMAevent (card|bout)\s*\|(.*?)\}\}', text, re.S):
        if m.group(1) == 'card':
            prelims = 'prelim' in m.group(2).lower()
            continue
        p = [x.strip() for x in m.group(2).split('|')]
        if len(p) < 4 or not re.fullmatch(r'vs?\.?', p[2], re.I):     # 'def.': already fought
            continue
        bouts.append((p[1], p[3], prelims))
    table = len(bouts)
    m = re.search(r'==+\s*Announced bouts\s*==+(.*?)(?:\n==|\Z)', text, re.S | re.I)
    for line in (m.group(1).split('\n') if m else []):
        b = re.match(r'\*\s*(?:[^:*]*:)?\s*(.+?)\s+vs?\.?\s+(.+?)\s*$', line)
        if b:
            bouts.append((b.group(1), b.group(2), False))
    out, seen, dropped, first_ok = [], set(), 0, None
    for i, (a, b, pre) in enumerate(bouts):
        a, b = _name(a), _name(b)
        if a is None or b is None or not (a or b):
            dropped += 1
            continue
        a, b = (a, b) if a else (b, a)
        key = tuple(sorted((_loose(a), _loose(b))))
        if key in seen or key[0] == key[1]:
            continue
        seen.add(key)
        if i == 0 and table:
            first_ok = len(out)
        out.append({'fighter1': a, 'fighter2': b or 'TBA', 'prelims': pre})
    main = first_ok
    for s in re.split(r'(?<=[a-z)]\.)\s+|\n', text):
        if re.search(r'\bheadlin\w* (?:the|this) (?:event|card)\b', s) and 'original' not in s.lower():
            words = set(_norm(s.translate(_FOLD)).split())
            hit = next((i for i, b in enumerate(out)
                        if all(_tokens(b[k]) and _tokens(b[k])[-1] in words for k in ('fighter1', 'fighter2'))), None)
            if hit is not None:
                main = hit
                break
    return {'bouts': out, 'main': main, 'unreadable': dropped}


# ---------------------------------------------------------------- reading it

def _ask(params, label, snapshots):
    """One API call; a refused one is asked again, twice at most, after
    Wikipedia's own waiting time."""
    for left in (2, 1, 0):
        try:
            data = _api(params, timeout=25)
            break
        except WikiUnavailable as e:
            if not left:
                _snapshot(label, None, b'', str(e), snapshots)
                raise
            time.sleep(RETRY_AFTER_S)
    _snapshot(label, 200, json.dumps(data, ensure_ascii=False).encode('utf-8'), None, snapshots)
    return data


def _snapshot(label, status, body, error, snapshots):
    try:
        import runs
        s = runs.save_snapshot('UFC-backup', label, 'https://en.wikipedia.org/w/api.php', status, body,
                               error=error, ext='json')
        if s:
            snapshots.append(s.get('file'))
    except Exception:
        pass


def _query(titles):
    return {'action': 'query', 'prop': 'revisions', 'rvprop': 'content|timestamp', 'rvslots': 'main',
            'redirects': 1, 'formatversion': 2, 'titles': '|'.join(titles)}


def _pages(data):
    """{title asked for: (article title, wikitext, revision time)}"""
    q = data.get('query', {})
    by_title = {}
    for p in q.get('pages', []):
        rev = (p.get('revisions') or [None])[0]
        if rev and not p.get('missing'):
            by_title[p['title']] = (p['title'], rev.get('slots', {}).get('main', {}).get('content') or '',
                                    rev.get('timestamp'))
    out = dict(by_title)
    for step in (q.get('redirects') or [], q.get('normalized') or []):
        for r in step:
            if r.get('to') in out:
                out[r['from']] = out[r['to']]
    return out


def scrape_ufc_wikipedia(today=None):
    """{'cards': [...], 'outcome': 'parsed' | 'http_error' | 'layout_unknown',
    'counts', 'snapshots', 'diagnostics'}. A card: parse_schedule's row plus
    'bouts', 'main', 'revised' (the article's last edit) and 'page' (its title)."""
    today = today or date.today()
    snapshots, last = [], (today + timedelta(days=DAYS_AHEAD)).isoformat()
    fail = lambda outcome, why: {'cards': [], 'outcome': outcome, 'counts': {'cards': 0, 'fights': 0},
                                 'snapshots': snapshots, 'diagnostics': {'error': why}}
    try:
        listed = _pages(_ask(_query([LIST_PAGE]), 'list', snapshots)).get(LIST_PAGE)
        rows = parse_schedule(listed[1]) if listed else None
        if not rows:
            return fail('layout_unknown', 'no "Scheduled events" table with dated UFC events')
        rows = [r for r in rows if today.isoformat() <= r['date'] <= last]
        titles = list(dict.fromkeys(r['page'] for r in rows if r['page']))[:40]
        pages = _pages(_ask(_query(titles), 'cards', snapshots)) if titles else {}
    except WikiUnavailable as e:
        return fail('http_error', str(e))
    unreadable = 0
    for r in rows:
        title, text, revised = pages.get(r['page']) or (LIST_PAGE, '', listed[2])
        got = parse_card(text)
        if len(got['bouts']) > MAX_BOUTS:
            got = {'bouts': [], 'main': None, 'unreadable': len(got['bouts'])}
        unreadable += got['unreadable']
        r.update(page=title, revised=revised, bouts=got['bouts'], main=got['main'])
    return {'cards': rows, 'outcome': 'parsed', 'snapshots': snapshots,
            'counts': {'cards': len(rows), 'fights': sum(len(r['bouts']) for r in rows)},
            'diagnostics': {'unreadable_bouts': unreadable}}


# ---------------------------------------------------------------- merging

def _tokens(name):
    t = [w for w in _norm((name or '').translate(_FOLD)).split() if w not in ('jr', 'sr', 'ii', 'iii')]
    return t or _norm(name).split()


def is_tba(name):
    return (name or '').strip().lower() in _TBA


def same_fighter(a, b):
    """The same person under two spellings on one card: 'Cam'/'Cameron Nelson',
    'Joo Sang Yoo'/'Yoo Joo-sang', 'Diego'/'Carlos Diego Ferreira'."""
    if is_tba(a) or is_tba(b):
        return False
    ta, tb = _tokens(a), _tokens(b)
    if _loose(a) == _loose(b) or sorted(''.join(ta)) == sorted(''.join(tb)) and set(ta) & set(tb):
        return True
    if min(len(ta), len(tb)) >= 2 and (set(ta) <= set(tb) or set(tb) <= set(ta)):
        return True
    return len(ta) > 1 and len(tb) > 1 and ta[-1] == tb[-1] and ta[0][:3] == tb[0][:3]


def same_bout(f, b):
    for x, y in ((b['fighter1'], b['fighter2']), (b['fighter2'], b['fighter1'])):
        one, two = same_fighter(f['fighter1'], x), same_fighter(f['fighter2'], y)
        if one and two:
            return True
        # one man certain: a shared part of the other's name is enough
        if one or two:
            rest = (f['fighter2'], y) if one else (f['fighter1'], x)
            if not is_tba(rest[0]) and not is_tba(rest[1]) and \
                    any(len(t) >= 4 for t in set(_tokens(rest[0])) & set(_tokens(rest[1]))):
                return True
            if is_tba(rest[0]) and is_tba(rest[1]):
                return True
    return False


def _shares_fighter(f, b):
    return any(same_fighter(f[k], b[j]) for k in ('fighter1', 'fighter2') for j in ('fighter1', 'fighter2'))


def _number(name):
    m = re.match(r'UFC (\d+)\b', name or '')
    return m.group(1) if m else None


def _stored_name_for(card, stored):
    """The stored event that is this card: the same UFC number, or a card
    within a day of it (a US evening is the next day in UTC)."""
    day, num = date.fromisoformat(card['date']), _number(card['name'])
    if num:
        for name in stored:
            if _number(name) == num:
                return name
    for name in stored:
        if ':' in name and _loose(name) == _loose(card['name']):
            return name
    for name, fs in stored.items():
        if num and _number(name):
            continue
        for f in fs:
            try:
                if abs((date.fromisoformat(f['date']) - day).days) <= 1:
                    return name
            except (KeyError, TypeError, ValueError):
                continue
    return None


def _newer(revised, as_of):
    try:
        read = lambda s: datetime.fromisoformat(s.replace('Z', '+00:00'))
        return read(revised) > read(as_of)
    except (AttributeError, TypeError, ValueError):
        return False


def merge(stored, cards, as_of=None, today=None):
    """Lay Wikipedia's cards over the stored UFC fights. Returns (fights, notes).

    as_of: when ESPN last answered. For each card Wikipedia lists:
      - a bout both have: the stored one, with its time and spelling;
      - a bout only Wikipedia has: added, with no start time;
      - a fighter with another opponent there: the later word wins, ESPN's last
        answer or the article's last edit. The new bout takes the old one's
        place and time;
      - a bout only the site has: kept, because "not listed" is not
        "cancelled", unless it came from Wikipedia and has left it.
    A card the site does not have is added, with no start time. A stored card
    Wikipedia does not list is left alone, unless it only ever came from there.
    An article with fewer than half of the bouts the site has is taken as
    damaged or unfinished: it adds nothing and removes nothing."""
    today_iso = (today or date.today()).isoformat()
    past = [dict(f) for f in stored if (f.get('date') or '') < today_iso]
    events = {}
    started = {f.get('event_name') for f in past}           # last night's prelims: this card is on
    for f in stored:
        if (f.get('date') or '') >= today_iso:
            events.setdefault(f.get('event_name') or '', []).append(dict(f))
    out, notes, done = [], [], set()
    for card in cards:
        if card['date'] < today_iso:
            continue
        name = _stored_name_for(card, {n: fs for n, fs in events.items() if n not in done})
        if name is None:
            if any(n and _number(n) == _number(card['name']) for n in started if _number(n or '')):
                continue
            out += _new_card(card)
            notes.append(f"new card: {card['name']} ({card['date']}), {len(card['bouts'])} bouts")
            continue
        done.add(name)
        if name in started:
            out += events[name]
            continue
        merged, said = _merge_card(name, events[name], card, as_of)
        out += merged
        notes += said
    for name, fs in events.items():
        if name in done:
            continue
        if fs and all(f.get('wiki_page') and f.get('wiki_only') for f in fs):
            notes.append(f'no longer listed: {name}')
            continue
        out += fs
    return past + out, notes


def _blank(card, event_name, f1, f2, day, prelims=False):
    return {'fighter1': f1, 'fighter2': f2, 'date': day, 'time': None, 'venue': card['venue'],
            'location': card['location'], 'sport': 'UFC', 'event_name': event_name, 'weight_class': '',
            'card_type': 'Prelims' if prelims else 'Main Card', 'wiki_page': card['page']}


def _new_card(card):
    """A card the site does not have. Its main event is named only when
    Wikipedia names one; until then the card leads with TBA vs TBA."""
    bouts = [dict(b) for b in card['bouts']]
    if card['main'] is not None:
        bouts.insert(0, bouts.pop(card['main']))
        bouts[0]['prelims'] = False
    else:
        bouts.insert(0, {'fighter1': 'TBA', 'fighter2': 'TBA', 'prelims': False})
    bouts.sort(key=lambda b: b['prelims'])
    return [dict(_blank(card, card['name'], b['fighter1'], b['fighter2'], card['date'], b['prelims']),
                 wiki_only=True, bout_order=i) for i, b in enumerate(bouts)]


def _merge_card(name, fs, card, as_of):
    notes, page = [], card['page']
    if all(f.get('wiki_only') for f in fs):                 # the site's card is Wikipedia's own
        fresh = _new_card(card)
        real = [f for f in fs if not is_tba(f['fighter1'])]
        if len(card['bouts']) * 2 < len(real):
            return fs, [f'{name}: article has {len(card["bouts"])} of {len(real)} bouts, not used']
        for n in fresh:
            old = next((f for f in fs if same_bout(f, n)), None)
            if old:
                n.update({k: old[k] for k in ('fighter1_image', 'fighter2_image') if old.get(k)
                          and same_fighter(old[k[:8]], n[k[:8]])})
        return fresh, notes
    fs = sorted(fs, key=lambda f: f.get('bout_order', 99))
    named = [f for f in fs if not (is_tba(f['fighter1']) and is_tba(f['fighter2']))]
    pairs, free = [], list(card['bouts'])
    for f in named:
        b = next((b for b in free if same_bout(f, b)), None)
        if b:
            free.remove(b)
            pairs.append((f, b))
    met = {id(f) for f, _ in pairs}
    known = len(pairs) + sum(1 for f in named if id(f) not in met and any(_shares_fighter(f, b) for b in free))
    if known * 2 < len(named):
        return fs, [f'{name}: article has {known} of {len(named)} bouts, not used']
    for f, _ in pairs:
        f['wiki_page'] = page
    later = _newer(card['revised'], as_of)
    if later and all(abs((date.fromisoformat(f['date']) - date.fromisoformat(card['date'])).days) > 1 for f in fs):
        notes.append(f"{name}: moved from {fs[0]['date']} to {card['date']}, start time not known")
        for f in fs:                                        # another day: the old start times say nothing
            f.update(date=card['date'], time=None)
            for k in ('time_estimated', 'source_start'):
                f.pop(k, None)
    main_bout = card['bouts'][card['main']] if card['main'] is not None else None
    lowest = 'Prelims' if any(f.get('card_type') == 'Prelims' for f in fs) else 'Main Card'
    low_day = min((f['date'] for f in fs if (f.get('card_type') or 'Main Card') == lowest), default=card['date'])
    out = []
    for f in fs:
        if id(f) in met:
            out.append(f)
            continue
        if f not in named:                                  # the stored 'TBA vs TBA' main event
            if main_bout in free:
                free.remove(main_bout)
                out.append(_take_place(f, main_bout, page))
                if out[-1].get('time'):                     # the time of a card with nobody on it
                    out[-1]['time_estimated'] = True
                notes.append(f"{name}: main event {main_bout['fighter1']} v {main_bout['fighter2']}")
            else:
                out.append(f)
            continue
        rivals = [b for b in free if _shares_fighter(f, b)]
        if rivals and (later or f.get('wiki_page')):
            new = rivals[0]
            free.remove(new)
            out.append(_take_place(f, new, page))
            notes.append(f"{name}: {f['fighter1']} v {f['fighter2']} is now {new['fighter1']} v {new['fighter2']}")
        elif rivals:                                        # ESPN spoke last
            free = [b for b in free if b not in rivals]
            out.append(f)
        elif f.get('wiki_page'):
            notes.append(f"{name}: {f['fighter1']} v {f['fighter2']} is off the card")
        else:
            out.append(f)
    for b in free:
        # one fighter, one bout: a leftover of a bout already placed adds nothing
        if any(_shares_fighter(f, b) for f in out):
            continue
        new = _blank(card, name, b['fighter1'], b['fighter2'], low_day, lowest == 'Prelims')
        new.update({k: fs[0][k] for k in ('venue', 'location') if fs[0].get(k)})
        out.append(new)
        notes.append(f"{name}: added {b['fighter1']} v {b['fighter2']}")
    if main_bout and later:                                 # another bout headlines it now
        i = next((i for i, f in enumerate(out) if same_bout(f, main_bout)), None)
        if i:
            top, lead = out[0], out.pop(i)
            lead.update(card_type='Main Card', date=top['date'], time=top.get('time'))
            if top.get('time_estimated'):
                lead['time_estimated'] = True
            out.insert(0, lead)
            notes.append(f"{name}: {lead['fighter1']} v {lead['fighter2']} leads the card")
    out.sort(key=lambda f: f.get('card_type') == 'Prelims')
    for i, f in enumerate(out):
        f['bout_order'] = i
    return out, notes


def _take_place(old, bout, page):
    """The new bout in the old one's slot: its day, time and part of the card."""
    new = {k: v for k, v in old.items() if not re.match(r'fighter[12]|result|is_past', k)}
    a, b = bout['fighter1'], bout['fighter2']
    if same_fighter(old['fighter2'], a) or same_fighter(old['fighter1'], b):
        a, b = b, a
    for k, n in (('fighter1', a), ('fighter2', b)):
        if same_fighter(old[k], n):
            n = old[k]
            if old.get(k + '_image'):
                new[k + '_image'] = old[k + '_image']
        new[k] = n
    new['wiki_page'] = page
    return new
