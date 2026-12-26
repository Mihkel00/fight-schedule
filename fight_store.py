"""
Fight data storage and rules: cache, results archive, last-good data,
manual time overrides, UFC card order, big-name fights.

Moved out of app.py unchanged (2026-10); app.py imports every module so
the routes register on the one Flask app.
"""
import json
import locks as _locks
import os
import re
import runs as _runs
import unicodedata
from admin_models import BigNameFighter
from datetime import date, datetime, timedelta
from core import data_path, logger
import formatting
import seo


# Big-name fighters - always show their fights (even non-title)
BIG_NAME_FIGHTERS = [
    # Top-ranked boxers
    'Naoya Inoue',
    'Terence Crawford',
    'Junto Nakatani',
    'Jaron Ennis',
    'Saul Alvarez',
    'Canelo Alvarez',  # Alternative name for Saul Alvarez
    'Shakur Stevenson',
    'David Benavidez',
    'Dmitrii Bivol',
    'Jesse Rodriguez',
    'Artur Beterbiev',
    'Devin Haney',
    'Gervonta Davis',
    'Teofimo Lopez',
    'Oleksandr Usyk',
    'Vergil Ortiz Jr',
    'Raymond Muratalla',
    'Zhanbek Alimkhanuly',
    'Rafael Espinoza',
    'Hamzah Sheeraz',
    'Nick Ball',
    'Xander Zayas',
    'Gilberto Ramirez',
    'Jermall Charlo',
    'Masamichi Yabuki',
    'Fabio Wardley',
    'Anthony Cacace',
    'Emanuel Navarrete',
    'Osleys Iglesias',
    'Jai Opetaia',
    'Subriel Matias',
    'Christian Mbilli',
    'Agit Kabayel',
    'Richardson Hitchins',
    'Oscar Collazo',
    'Liam Paro',
    'Jaime Munguia',
    'Brian Norman Jr',
    'Keyshawn Davis',
    'Eduardo Nunez',
    'Ricardo Rafael Sandoval',
    'Adam Azim',
    'Kenshiro Teraji',
    'Daniel Dubois',
    'Arnold Barboza Jr',
    'Ricardo Majika',
    'Diego Pacheco',
    'Luis Nery',
    'Stephen Fulton',
    'Callum Smith',
    'Sebastian Fundora',
    
    # Popular/celebrity boxers
    'Jake Paul',
    'Logan Paul',
    'Tommy Fury',
    'KSI',
    
    # Legends still fighting
    'Tyson Fury',
    'Anthony Joshua',
    'Manny Pacquiao',
]


# Cache file path (in persistent data directory)
CACHE_FILE = data_path('fights_cache.json')


CACHE_DURATION = timedelta(hours=6)  # Refresh every 6 hours


# Past events are kept for this long so results can be shown and the event
# URLs keep working (instead of vanishing the morning after).
RESULTS_WINDOW_DAYS = 30


# How long a finished fight may sit without a result before we stop calling it
# "pending". Wikipedia records notable bouts within hours; small-hall fights
# whose fighters have no article never get one.
RESULT_GRACE_DAYS = 3


def _retention_cutoff_iso():
    return (date.today() - timedelta(days=RESULTS_WINDOW_DAYS)).isoformat()


def upcoming_only(fights):
    today_iso = date.today().isoformat()
    return [f for f in fights if f.get('date', '') >= today_iso]


def recent_results(fights):
    """Past fights (newest first) within the retention window."""
    today_iso = date.today().isoformat()
    past = [f for f in fights if f.get('date', '') < today_iso]
    return sorted(past, key=lambda f: f.get('date', ''), reverse=True)


def load_time_overrides():
    """Load manual time overrides from persistent data directory"""
    try:
        with open(data_path('time_overrides.json'), 'r', encoding='utf-8') as f:
            return json.load(f)
    except FileNotFoundError:
        return {}
    except Exception as e:
        print(f"Error loading time overrides: {e}")
        return {}


def get_fight_key(fight):
    """Generate unique key for a fight (used for time overrides)"""
    return f"{fight['fighter1']} vs {fight['fighter2']}|{fight['date']}"


_CLOCK = re.compile(r'^([01]?\d|2[0-3]):([0-5]\d)$')


def clean_override_time(value):
    """A hand-typed time as the site stores one: 24-hour UTC, 'HH:MM'.
    '9:05' -> '09:05'. Anything else ('9:00 PM ET', '25:00', '') -> None."""
    m = _CLOCK.match(str(value or '').strip())
    return f"{int(m.group(1)):02d}:{m.group(2)}" if m else None


def apply_time_overrides(fights):
    """Apply the admin's time overrides. An override is a time somebody
    checked, so the fight stops being an estimate. A value that is not a
    clock time is left out: it would be shown wrong and break the calendar
    feed (MISTAKES.md 2026-12-09)."""
    overrides = load_time_overrides()

    if not overrides:
        return fights

    applied_count = 0
    for fight in fights:
        fight_key = get_fight_key(fight)
        if fight_key in overrides:
            new_time = clean_override_time(overrides[fight_key])
            if not new_time:
                logger.warning(f"Time override ignored, not a 24-hour time: {fight_key} -> {overrides[fight_key]!r}")
                continue
            old_time = fight.get('time', 'TBA')
            fight['time'] = new_time
            fight['time_estimated'] = False
            print(f"Time override applied: {fight['fighter1']} vs {fight['fighter2']}: {old_time} → {fight['time']}")
            applied_count += 1

    if applied_count > 0:
        print(f"\n✓ Applied {applied_count} manual time override(s)\n")

    return fights
    
    applied_count = 0
    for fight in fights:
        fight_key = get_fight_key(fight)
        if fight_key in overrides:
            old_time = fight.get('time', 'TBA')
            fight['time'] = overrides[fight_key]
            print(f"Time override applied: {fight['fighter1']} vs {fight['fighter2']}: {old_time} → {fight['time']}")
            applied_count += 1
    
    if applied_count > 0:
        print(f"\n✓ Applied {applied_count} manual time override(s)\n")
    
    return fights


# Hand-checked start times (see MISTAKES.md 2026-12-09). The file ships with
# the code, unlike time_overrides.json, which lives on the volume and is
# edited in the admin. Each entry names a card (sport plus venue or
# event_name), and under "times" maps what the source says ("YYYY-MM-DD
# HH:MM", UTC) to what the broadcaster or promoter says. It applies only while
# the source still says exactly that, so a source that corrects itself wins,
# and it says where the right time came from ("evidence", "checked").
TIME_CORRECTIONS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'time_corrections.json')


def load_time_corrections():
    try:
        with open(TIME_CORRECTIONS_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except FileNotFoundError:
        return []
    except Exception as e:
        logger.error(f"time_corrections.json could not be read: {e}")
        return []


def _correction_matches_card(fight, c):
    keys = [k for k in ('venue', 'event_name') if c.get(k)]
    return bool(keys) and c.get('sport') == fight.get('sport') and all(fight.get(k) == c[k] for k in keys)


def _named_pair(c):
    """The two fighters an entry's 'card' names ('A vs B'), or None."""
    parts = re.split(r'\s+vs\.?\s+', c.get('card') or '', maxsplit=1)
    return tuple(sorted(p.strip().lower() for p in parts)) if len(parts) == 2 and all(parts) else None


def _correction_for(fight, corrections, cards_named=()):
    """(entry, corrected start) for a fight, or (None, None).

    The plain case: the source says exactly what the entry replaces. The other
    case (MISTAKES.md 2026-12-09, Fury v Joshua): the source has moved its own
    *estimate* on the same day. A hand-checked time outranks an estimate, so
    the entry still applies, provided it is the same card (the fight the entry
    names is on it, same place, same day) and the entry gives that day one
    start. A time the source does not call an estimate, or another day, and
    the source wins."""
    said = f"{fight.get('date')} {fight.get('time')}"
    for c in corrections:
        if _correction_matches_card(fight, c) and said in (c.get('times') or {}):
            return c, c['times'][said]
    if not (fight.get('time_estimated') or fight.get('time') == 'TBA'):
        return None, None
    for i, c in enumerate(corrections):
        if not _correction_matches_card(fight, c) or (i, fight.get('date')) not in cards_named:
            continue
        targets = {v for k, v in (c.get('times') or {}).items() if k[:10] == fight.get('date')}
        if len(targets) == 1:
            return c, targets.pop()
    return None, None


def apply_time_corrections(fights, corrections=None):
    """Replace a start time the source has wrong with the hand-checked one.
    The fight keeps what the source said in 'source_start', which also marks it
    as done: a corrected fight is never corrected twice, so this is safe on
    fresh scraper output and on a cache written before a correction existed.
    A boxing page's address carries the date, so the old address is found
    again through 'source_start' (site_pages.boxing_event_detail)."""
    corrections = load_time_corrections() if corrections is None else corrections
    if not corrections:
        return fights
    # (entry, source day) pairs whose named fight is listed at the entry's place on that day
    cards_named = set()
    for i, c in enumerate(corrections):
        pair = _named_pair(c)
        for f in fights:
            if pair and _pair(f) == pair and _correction_matches_card(f, c):
                cards_named.add((i, (f.get('source_start') or f.get('date') or '')[:10]))
    applied = 0
    for fight in fights:
        if fight.get('source_start'):
            continue
        c, start = _correction_for(fight, corrections, cards_named)
        if not c:
            continue
        said = f"{fight['date']} {fight['time']}"
        new_date, new_time = start.split(' ')
        fight['source_start'] = said
        fight['date'], fight['time'] = new_date, new_time
        if 'estimated' in c:
            fight['time_estimated'] = bool(c['estimated'])
        applied += 1
    if applied:
        logger.info(f"Time corrections applied to {applied} fight(s)")
    return fights


# ── Cards kept by hand ───────────────────────────────────────────────────────
# The schedule is what the sources list, and a source can stop listing a card
# that is still on (MISTAKES.md 2026-12-09: Bivol v Smith, three days out).
# kept_cards.json, in the repo, holds such a card: what the site should show,
# who says the card is on ("evidence") and the day that was read ("checked").
# The source wins: once it lists any bout of the card again, on any date, the
# entry does nothing. It cannot say a card is cancelled; taking the entry out
# of the file does, and the card is gone at the next page load.
KEPT_CARDS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'kept_cards.json')
_KEPT_CARD_FIELDS = ('date', 'time', 'venue', 'location', 'streaming')


def load_kept_cards():
    try:
        with open(KEPT_CARDS_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except FileNotFoundError:
        return []
    except Exception as e:
        logger.error(f"kept_cards.json could not be read: {e}")
        return []


def _pair(f):
    return tuple(sorted([(f.get('fighter1') or '').strip().lower(), (f.get('fighter2') or '').strip().lower()]))


def _pair_folded(f):
    """_pair without accents: a source writes 'Lukasz Puczynski' for 'Łukasz Puczyński'."""
    def fold(name):
        name = unicodedata.normalize('NFKD', (name or '').strip().lower().translate(str.maketrans('łøđ', 'lod')))
        return ''.join(c for c in name if not unicodedata.combining(c))
    return tuple(sorted([fold(f.get('fighter1')), fold(f.get('fighter2'))]))


def kept_card_fights(entry):
    """An entry's bouts with the fields a scraped fight has, marked 'kept'."""
    out = []
    for bout in entry.get('fights') or []:
        f = {'sport': entry.get('sport'), 'time_estimated': bool(entry.get('estimated', False)),
             'weight_class': '', 'rounds': None, 'is_main_event': False}
        f.update({k: entry[k] for k in _KEPT_CARD_FIELDS if k in entry})
        f.update(bout)
        f['kept'] = True
        out.append(f)
    return out


# Channels the source does not list: a card on a national service as well as the
# one the source names (extra_channels.json, in the repo). Shown on the fight's
# page with the country each covers; the lists keep the source's channel.
EXTRA_CHANNELS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'extra_channels.json')


def extra_channels(fight, entries=None):
    """The hand-added entry for this fight's card, or None."""
    if entries is None:
        try:
            with open(EXTRA_CHANNELS_FILE, 'r', encoding='utf-8') as f:
                entries = json.load(f)
        except Exception as e:
            logger.error(f"extra_channels.json could not be read: {e}")
            return None
    return next((c for c in entries if all(c.get(k) and c[k] == fight.get(k) for k in ('sport', 'date', 'venue'))), None)


def _stored_image(name):
    try:
        import image_pipeline   # a read of stored data; imported late, it is not needed to load this module
        return image_pipeline.image_for(name)
    except Exception as e:
        logger.warning(f"no stored image looked up for {name}: {e}")
        return None


def apply_kept_cards(fights, cards=None):
    """Add the hand-kept cards the sources do not list, and take out a kept
    fight whose entry is gone or whose card the source lists again. Safe on
    fresh scraper output and on a cache that already holds kept fights: those
    are brought up to the file and keep their images."""
    cards = load_kept_cards() if cards is None else cards
    if not cards and not any(f.get('kept') for f in fights):
        return fights
    listed = {(f.get('sport'), _pair_folded(f)) for f in fights if not f.get('kept')}
    cutoff = _retention_cutoff_iso()
    wanted = {}
    for entry in cards:
        bouts = kept_card_fights(entry)
        if any((b.get('sport'), _pair_folded(b)) in listed for b in bouts):
            continue                                    # the source lists the card: the source wins
        if all((b.get('date') or '') < cutoff for b in bouts):
            continue                                    # long over: the results archive has it
        for b in bouts:
            wanted[_fight_key(b)] = b
    out, have = [], set()
    for f in fights:
        if f.get('kept'):
            key = _fight_key(f)
            if key not in wanted:
                continue
            f.update(wanted[key])
            have.add(key)
        out.append(f)
    added = [b for key, b in wanted.items() if key not in have]
    for b in added:
        for side in ('fighter1', 'fighter2'):
            image = _stored_image(b.get(side))
            if image:
                b[f'{side}_image'] = image
        out.append(b)
    if added:
        out.sort(key=lambda x: x.get('date') or '9999-12-31')   # stable: a card's bouts stay in their order
        logger.info(f"Kept cards: {len(added)} fight(s) the sources do not list")
    return out


# ── Cards held through fight week ────────────────────────────────────────────
# boxingschedule.co drops cards that are on: of the main events it stopped
# listing within a week of their day between 19 Nov and 9 Dec 2026, three
# (Yabuki v Fajardo, Odiase v Perez, Bivol v Smith) went ahead. So a whole
# card that leaves the source inside HOLD_DAYS of its day stays on the site
# until that day, marked 'held'; the scrape report says so. Not held: a bout
# that leaves a card the source still lists (the source edited the card; the
# card is known by its event name or by its venue, on its day), and a card
# whose main-event fighters are listed in another fight (rearranged). A held
# card stays held bout by bout: taking its main event off by hand leaves the
# rest. The source cannot say "cancelled"; removed_fights.json can.
HOLD_DAYS = 7


def _placeholder(name):
    return (name or '').strip().lower() in ('', 'tba', 'tbd', 'tbc', 'opponent tba', 'to be announced')


def _card_key(f):
    """The card a fight is on, as the source dated it: (sport, event or venue, day)."""
    return (f.get('sport'), f.get('event_name') or f.get('venue') or '', (f.get('source_start') or f.get('date') or '')[:10])


def _card_marks(f):
    """Every way a fight says which card it is on. A card the source renames
    (a UFC night whose main event falls out) keeps its venue and its day."""
    day = (f.get('source_start') or f.get('date') or '')[:10]
    return {(f.get('sport'), k, f[k], day) for k in ('event_name', 'venue') if f.get(k)}


def _is_main(f):
    return bool(f.get('is_main_event')) or f.get('bout_order') == 0


def hold_dropped_cards(fights, previous, today=None, sports_ok=None):
    """fights: a fresh scrape. previous: the schedule as it stood. Returns
    fights plus the cards the source dropped in fight week (see above)."""
    today = today or date.today().isoformat()
    limit = (date.fromisoformat(today) + timedelta(days=HOLD_DAYS)).isoformat()
    ok = sports_ok or {}
    listed = {(f.get('sport'), _pair(f)) for f in fights}
    cards = {m for f in fights for m in _card_marks(f)}
    names = {(f.get('sport'), n.strip().lower()) for f in fights
             for n in (f.get('fighter1'), f.get('fighter2')) if not _placeholder(n)}
    gone = {}
    for f in previous:
        if f.get('kept') or ok.get(f.get('sport'), True) is False:
            continue
        if not (today < (f.get('date') or '') <= limit) or (f.get('sport'), _pair(f)) in listed:
            continue
        gone.setdefault(_card_key(f), []).append(f)
    held = []
    for key, bouts in gone.items():
        if any(_card_marks(b) & cards for b in bouts):
            continue                                   # the source still lists the card: it edited it
        main = next((b for b in bouts if _is_main(b)), None)
        if not main and not all(b.get('held') for b in bouts):
            continue                                   # undercard bouts alone are not a card
        if main and any((main.get('sport'), (n or '').strip().lower()) in names
                        for n in (main.get('fighter1'), main.get('fighter2')) if not _placeholder(n)):
            continue                                   # its main event is fighting somewhere else
        for b in bouts:
            b = dict(b)
            b['held'] = True
            b.setdefault('held_since', today)
            held.append(b)
    if not held:
        return fights
    logger.warning(f"Held {len(held)} fight(s) on {len({_card_key(b) for b in held})} card(s) the source dropped in fight week")
    return fights + held


# ── Fights removed by hand ───────────────────────────────────────────────────
# A fight that is off while the source still lists it (Garner v Dickens was
# postponed on 30 Nov 2026 and listed until 9 Dec), or that is being held.
# removed_fights.json, in the repo: the bouts, the day, who says it is off.
# It names a day, so a fight put back on another day is listed again.
# 'status' says what happened: 'cancelled' (the default) and 'postponed' keep
# the fight's address, which says so (site_pages.fight_off_page, MISTAKES.md
# 2026-12-09); 'removed' is for a listing that was never a fight, and its
# address is a 404. All three take the fight out of the schedule.
REMOVED_STATUSES = ('cancelled', 'postponed', 'removed')
REMOVED_FIGHTS_FILE = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'removed_fights.json')


def load_removed_fights():
    try:
        with open(REMOVED_FIGHTS_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, list) else []
    except FileNotFoundError:
        return []
    except Exception as e:
        logger.error(f"removed_fights.json could not be read: {e}")
        return []


def removed_status(entry):
    status = str(entry.get('status') or 'cancelled').lower()
    return status if status in REMOVED_STATUSES else 'cancelled'


def off_entries(removed=None):
    """The entries whose fight keeps its address: confirmed cancelled or
    postponed, and not longer ago than a finished fight is kept."""
    removed = load_removed_fights() if removed is None else removed
    cutoff = _retention_cutoff_iso()
    return [e for e in removed if removed_status(e) != 'removed' and e.get('fights') and (e.get('date') or '') >= cutoff]


def removed_keys(removed):
    return {(e.get('sport'), _pair(b), e.get('date')) for e in removed for b in e.get('fights') or []}


def apply_removed_fights(fights, removed=None):
    removed = load_removed_fights() if removed is None else removed
    keys = removed_keys(removed)
    if not keys:
        return fights
    out = [f for f in fights
           if not ({(f.get('sport'), _pair(f), f.get('date')),
                    (f.get('sport'), _pair(f), (f.get('source_start') or '')[:10])} & keys)]
    if len(out) != len(fights):
        logger.info(f"Removed by hand: {len(fights) - len(out)} fight(s)")
    return out


def is_big_name_fight(fight):
    """Check if fight involves a big-name fighter"""
    model = BigNameFighter()
    fighter1 = fight.get('fighter1', '')
    fighter2 = fight.get('fighter2', '')

    return model.is_big_name(fighter1) or model.is_big_name(fighter2)


def score_fight_for_featuring(fight, today_date):
    """
    Score a fight for the Featured section. Higher = more prominent.

    Scoring:
      +50  Title fight
      +30  Big-name fighter involved
      +20  Main event / main card
      +10  Has confirmed (non-estimated) time
      +5   Per day closer (max 7 days out = +35 for today, +5 for 7 days away)
    """
    score = 0

    # Title fight
    wc = fight.get('weight_class', '')
    if 'Title' in wc or fight.get('card_type') == 'Title':
        score += 50

    # Big-name fighter
    if is_big_name_fight(fight):
        score += 30

    # Main event / main card
    if fight.get('is_main_event') or fight.get('card_type') == 'Main Card':
        score += 20

    # Confirmed time (not TBA, not estimated)
    time_val = fight.get('time', 'TBA')
    if time_val and time_val != 'TBA' and not fight.get('time_estimated', False):
        score += 10

    # Proximity bonus: closer fights score higher
    try:
        from datetime import date as date_cls
        fight_date = date_cls.fromisoformat(fight['date'])
        days_away = (fight_date - today_date).days
        if 0 <= days_away <= 7:
            score += max(0, (8 - days_away) * 5)  # today=+40, tomorrow=+35, ... 7 days=+5
    except (ValueError, KeyError):
        pass

    return score


_EPOCH = datetime(2000, 1, 1)


def _bout_start(f):
    try:
        return datetime.strptime(f"{f.get('date')} {f.get('time')}", '%Y-%m-%d %H:%M')
    except (TypeError, ValueError):
        return None


def _name_in_text(name, text):
    """True if some word of the fighter's name (3+ letters, not a suffix)
    appears as a whole word in text. Handles 'Wang Cong' in 'Silva vs. Wang'
    (family name first) as well as 'Silva' in it."""
    def fold(t):   # 'Procházka' -> 'prochazka', so accents on either side don't matter
        return ''.join(c for c in unicodedata.normalize('NFKD', t or '') if not unicodedata.combining(c)).lower()
    text = fold(text)
    words = [w for w in re.findall(r'\w{3,}', fold(name)) if w not in formatting._NAME_SUFFIXES]
    return any(re.search(r'\b' + re.escape(w) + r'\b', text) for w in words)


def _named_in_title(f, title):
    t = (title or '').lower()
    return bool(t) and all(_name_in_text(f.get(k) or '', t) for k in ('fighter1', 'fighter2'))


def normalize_ufc_cards(fights):
    """Put each UFC card's main event first and label main card vs prelims from
    the data, not from list order. ESPN lists bouts earliest first (main event
    last) and labels them all 'Main Card'; the site treats the first bout of an
    event as its main event. Order within a card: latest start first, the bout
    named in the event title first of all. Idempotent (stores 'bout_order')."""
    groups, order = {}, []
    for f in fights:
        if f.get('sport') == 'UFC' and f.get('event_name'):
            key = f['event_name']
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(f)
    if not groups:
        return fights
    for key in order:
        g = groups[key]
        if all('bout_order' in f for f in g):
            g.sort(key=lambda f: f['bout_order'])
            continue
        starts = {_bout_start(f) for f in g} - {None}
        if len(starts) > 1:
            # ESPN order is earliest first: reverse it, then latest segment first
            g.reverse()
            g.sort(key=lambda f: (_bout_start(f) is None, -((_bout_start(f) or _EPOCH) - _EPOCH).total_seconds()))
            latest = max(starts)
            if all((f.get('card_type') or 'Main Card') == 'Main Card' for f in g):
                for f in g:
                    f['card_type'] = 'Main Card' if _bout_start(f) == latest else 'Prelims'
        named = next((f for f in g if _named_in_title(f, key)), None)
        if named is not None and g[0] is not named:
            g.remove(named)
            g.insert(0, named)
        for i, f in enumerate(g):
            f['bout_order'] = i
    out, done = [], set()
    for f in fights:
        if f.get('sport') == 'UFC' and f.get('event_name'):
            key = f['event_name']
            if key in done:
                continue
            done.add(key)
            out.extend(groups[key])
        else:
            out.append(f)
    return out


def load_cache(max_age_hours=None):
    """
    Load cached fight data if it exists and is fresh
    
    Args:
        max_age_hours: If provided, accept cache up to this many hours old (for fallback scenarios)
    """
    if not os.path.exists(CACHE_FILE):
        logger.debug("No cache file found")
        return None
    
    try:
        with open(CACHE_FILE, 'r') as f:
            cache_data = json.load(f)
            
        # Check if cache is still fresh
        cache_time = datetime.fromisoformat(cache_data['timestamp'])
        age = datetime.now() - cache_time
        
        # Use custom max age if provided (for fallback), otherwise use default CACHE_DURATION
        max_age = timedelta(hours=max_age_hours) if max_age_hours else CACHE_DURATION
        
        if age < max_age:
            if max_age_hours:
                logger.warning(f"[FALLBACK] Using stale cache from {cache_time.strftime('%Y-%m-%d %H:%M:%S')} (age: {age.seconds//3600} hours)")
            else:
                logger.info(f"[OK] Using cached data from {cache_time.strftime('%Y-%m-%d %H:%M:%S')} (age: {age.seconds//60} minutes)")
            
            # Apply time overrides to cached data
            fights = cache_data['fights']
            # A cache written before listings were deduplicated may hold repeats
            _seen = set()
            fights = [f for f in fights if not (_fight_key(f) in _seen or _seen.add(_fight_key(f)))]
            # A cache written before a correction was added still has the source's time
            fights = apply_time_corrections(fights)
            # ...and one written before a card was kept by hand does not have it
            fights = apply_kept_cards(fights)
            fights = apply_removed_fights(fights)
            fights = normalize_ufc_cards(fights)
            fights = apply_time_overrides(fights)

            # Drop events older than the results window so stale cache served
            # during a scraper outage never shows ancient fights.
            cutoff = _retention_cutoff_iso()
            fights = [f for f in fights if f.get('date', '') >= cutoff]

            logger.info(f"  Loaded {len(fights)} fights from cache (incl. last {RESULTS_WINDOW_DAYS}d results)")
            return fights
        else:
            logger.info(f"[X] Cache expired (age: {age.seconds//3600} hours), fetching new data...")
            return None
    except Exception as e:
        logger.error(f"Error loading cache: {e}")
        return None


def save_cache(fights, keep_timestamp=False):
    """Save fight data to cache with timestamp. keep_timestamp=True (manual
    restores) leaves the scrape schedule untouched."""
    try:
        stamp = datetime.now().isoformat()
        if keep_timestamp:
            try:
                with open(CACHE_FILE) as fh:
                    stamp = json.load(fh).get('timestamp') or stamp
            except Exception:
                pass
        cache_data = {
            'timestamp': stamp,
            'fights': fights
        }
        # write-then-rename: readers in the other worker never see a half-written file
        _runs.write_json_atomic(CACHE_FILE, cache_data)
        logger.info(f"[OK] Cache saved: {len(fights)} fights at {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    except Exception as e:
        logger.error(f"Error saving cache: {e}")
        return
    archive_results(fights)
    seo.sync_page_versions(fights, reason='scrape')


RESULTS_ARCHIVE_FILE = data_path('results_archive.json')


def _fight_key(f):
    return (tuple(sorted([(f.get('fighter1') or '').lower(), (f.get('fighter2') or '').lower()])), f.get('date'))


def load_results_archive():
    try:
        with open(RESULTS_ARCHIVE_FILE) as fh:
            return json.load(fh)
    except Exception:
        return []


def archive_results(fights):
    """Add fights dated today or earlier to the archive (existing entries are
    updated in place, e.g. a corrected time). Safe across workers."""
    today_iso = date.today().isoformat()
    due = [f for f in fights if f.get('date') and f['date'] <= today_iso]
    if not due:
        return 0
    with _locks.job_lock('results_archive', wait_seconds=10) as got:
        if not got:
            logger.warning("results archive busy; will retry on next save")
            return 0
        archive = load_results_archive()
        index = {_fight_key(f): i for i, f in enumerate(archive)}
        added = 0
        for f in due:
            clean = {k: v for k, v in f.items() if k in _ARCHIVE_FIELDS}
            k = _fight_key(clean)
            if k in index:
                archive[index[k]].update(clean)
            else:
                index[k] = len(archive)
                archive.append(clean)
                added += 1
        archive.sort(key=lambda x: x.get('date') or '')
        _runs.write_json_atomic(RESULTS_ARCHIVE_FILE, archive)
    if added:
        logger.info(f"Results archive: +{added} fights ({len(archive)} total)")
    return added


LAST_GOOD_FILE = data_path('last_good.json')


def load_last_good(sport):
    try:
        with open(LAST_GOOD_FILE) as fh:
            return (json.load(fh).get(sport) or {}).get('fights') or []
    except Exception:
        return []


def save_last_good(sport, fights, merge=False):
    """Store a source's fights as its last known-good set (merge=True adds to
    the existing set instead of replacing it, used by manual restores)."""
    with _locks.job_lock('last_good', wait_seconds=10) as got:
        if not got:
            return
        try:
            with open(LAST_GOOD_FILE) as fh:
                data = json.load(fh)
        except Exception:
            data = {}
        clean = [{k: v for k, v in f.items() if k in _ARCHIVE_FIELDS} for f in fights]
        if merge:
            existing = (data.get(sport) or {}).get('fights') or []
            keys = {_fight_key(f) for f in clean}
            clean = [f for f in existing if _fight_key(f) not in keys] + clean
        data[sport] = {'saved_at': datetime.utcnow().isoformat() + 'Z', 'fights': clean}
        _runs.write_json_atomic(LAST_GOOD_FILE, data)


# Only scraped fields are archived; derived fields (images, tape, results) are
# recomputed on display so they always reflect the latest data.
_ARCHIVE_FIELDS = ('fighter1', 'fighter2', 'date', 'time', 'time_estimated', 'venue', 'location', 'sport',
                   'event_name', 'weight_class', 'card_type', 'rounds', 'is_main_event', 'streaming',
                   'bout_order', 'source_start')


def archived_fights(live):
    """Finished fights older than the results window, from the archive. Their
    pages stay online (and in the sitemap) after they leave the lists, so
    links and search results for past fights keep working."""
    cutoff = _retention_cutoff_iso()
    seen = {_fight_key(f) for f in live}
    old = [dict(f) for f in load_results_archive()
           if f.get('date', '') < cutoff and _fight_key(f) not in seen]
    return normalize_ufc_cards(old) if old else []
