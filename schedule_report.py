"""
What changed at a scrape, and which hand fixes still hold.

The schedule is what the sources list, and a source changes its page without
saying so: a card leaves, a time moves, a hand-checked time stops matching
(MISTAKES.md 2026-12-09). Every scrape compares what the sources listed with
what they listed before and writes down the difference:

    left      listed before, not now, and its day has not come
    changed   one of its fighters is listed in another fight now: an opponent
              named or replaced, not a card that left
    moved     the same fight, a different day or time at the source
    new       listed now, not before
    fixes     each hand fix (time_corrections.json, kept_cards.json,
              removed_fights.json, the admin's time overrides) and each card
              held through fight week, and whether it still does anything

"look" holds the few lines a person should read; they are emailed once
(alerts.py) and shown in the admin and the debug API (part=changes).
Nothing here changes what the site shows.
"""
from datetime import date, datetime

import fight_store
import runs as _runs
from invariants import is_placeholder
from core import data_path, logger

REPORT_FILE = data_path('schedule_changes.json')
NEAR_DAYS = 14          # a main event this close is worth a person's look when it leaves or moves
QUIET_DAYS = {'Boxing': 10}   # no new card at the source for this long is worth a look (19 Nov to 9 Dec 2026: none)
KEEP_REPORTS = 60
KEEP_NOTIFIED = 500


def _said(f):
    """What the source said for a fight: a corrected fight keeps it in source_start."""
    return f.get('source_start') or f"{f.get('date')} {f.get('time')}"


def _is_main(f):
    return bool(f.get('is_main_event')) or f.get('bout_order') == 0


def _days_out(day, today):
    try:
        return (date.fromisoformat(day) - date.fromisoformat(today)).days
    except (TypeError, ValueError):
        return None


def _line(f, today, **more):
    said = _said(f)
    return dict({'sport': f.get('sport'), 'fight': f"{f.get('fighter1')} v {f.get('fighter2')}",
                 'date': said[:10], 'days_out': _days_out(said[:10], today), 'main': _is_main(f),
                 'card': f.get('event_name') or f.get('venue') or ''}, **more)


def _listed(fights, today):
    """Coming fights as the sources list them: {(sport, pair): fight}. A card
    kept by hand or held is not the source's, and a finished one is not coming."""
    return {(f.get('sport'), fight_store._pair(f)): f for f in fights
            if not f.get('kept') and not f.get('held') and _said(f)[:10] >= today}


def _correction_states(after, corrections, today):
    out = []
    for c in corrections:
        times = c.get('times') or {}
        days = {k[:10] for k in times}
        keys = [k for k in ('venue', 'event_name') if c.get(k)]
        card = [f for f in after if not f.get('kept') and f.get('sport') == c.get('sport') and keys
                and all(f.get(k) == c[k] for k in keys) and _said(f)[:10] in days]
        # a bout the UFC backup added (scrapers/ufc_wikipedia.py) has no time: that is not the source giving another one
        missed = sorted({_said(f) for f in card if not f.get('source_start') and not (f.get('wiki_page') and not f.get('time'))})
        if not card:
            state = 'over' if days and max(days) < today else 'card not listed'
        elif missed:
            state = 'not applied'
        else:
            state = 'applied'
        # a checked time that holds over an estimate the entry never named
        outlasts = sorted({f['source_start'] for f in card if f.get('source_start') and f['source_start'] not in times})
        out.append({'kind': 'correction', 'card': c.get('card'), 'state': state, 'bouts': len(card),
                    'source_says': missed, 'expects': sorted(times), 'outlasts': outlasts})
    return out


def _kept_states(after, kept, today):
    listed = {(f.get('sport'), fight_store._pair_folded(f)) for f in after if not f.get('kept')}
    out = []
    for entry in kept:
        bouts = fight_store.kept_card_fights(entry)
        if any((b.get('sport'), fight_store._pair_folded(b)) in listed for b in bouts):
            state = 'source lists it again'
        elif (entry.get('date') or '') < today:
            state = 'over'
        else:
            state = 'kept'
        out.append({'kind': 'kept card', 'card': entry.get('card'), 'state': state, 'bouts': len(bouts),
                    'date': entry.get('date'), 'checked': entry.get('checked')})
    return out


def _held_states(after, today):
    cards = {}
    for f in after:
        if f.get('held') and (f.get('date') or '') >= today:
            cards.setdefault(fight_store._card_key(f), []).append(f)
    out = []
    for key, bouts in cards.items():
        main = next((b for b in bouts if _is_main(b)), bouts[0])
        out.append({'kind': 'held card', 'card': f"{main.get('fighter1')} vs {main.get('fighter2')}", 'state': 'held',
                    'bouts': len(bouts), 'date': main.get('date'), 'since': main.get('held_since')})
    return out


def _removed_states(listed_raw, removed, today):
    """listed_raw: what the sources list before anything is removed."""
    out = []
    for e in removed:
        pairs = {fight_store._pair(b) for b in e.get('fights') or []}
        there = [f for f in listed_raw if f.get('sport') == e.get('sport') and fight_store._pair(f) in pairs
                 and e.get('date') in (f.get('date'), _said(f)[:10])]
        status = fight_store.removed_status(e)
        # a cancelled or postponed fight keeps its page, so its entry does something whatever the source lists
        state = ('over' if (e.get('date') or '') < today else status if status != 'removed'
                 else 'removed' if there else 'not listed anyway')
        out.append({'kind': 'removed fight', 'card': e.get('card'), 'state': state, 'bouts': len(pairs),
                    'date': e.get('date'), 'checked': e.get('checked'), 'listed': bool(there)})
    return out


def _override_states(after, overrides):
    keys = {fight_store.get_fight_key(f) for f in after}
    return [{'kind': 'time override', 'card': k, 'state': 'applied' if k in keys else 'matches no fight'}
            for k in sorted(overrides)]


def build(before, after, today=None, corrections=None, kept=None, overrides=None, sources_ok=None,
          removed=None, listed_raw=None):
    """The report for one scrape. before: the schedule as it stood; after: as
    it is about to be saved. sources_ok: {'Boxing': bool, 'UFC': bool}; a
    sport whose scrape failed was carried forward and has nothing to compare.
    listed_raw: the scrape before anything was removed by hand (default: after)."""
    today = today or date.today().isoformat()
    corrections = fight_store.load_time_corrections() if corrections is None else corrections
    kept = fight_store.load_kept_cards() if kept is None else kept
    overrides = fight_store.load_time_overrides() if overrides is None else overrides
    removed = fight_store.load_removed_fights() if removed is None else removed
    ok = sources_ok or {}
    was, now = _listed(before, today), _listed(after, today)
    kept_pairs = {(f.get('sport'), fight_store._pair(f)) for f in after if f.get('kept')}
    held_pairs = {(f.get('sport'), fight_store._pair(f)) for f in after if f.get('held')}
    cards_now = {m for f in now.values() for m in fight_store._card_marks(f)}
    by_name = {}
    for key, f in now.items():
        for name in (f.get('fighter1'), f.get('fighter2')):
            if not is_placeholder(name):
                by_name.setdefault((key[0], name.strip().lower()), f)
    left, changed, moved, new = [], [], [], []
    for key, f in was.items():
        if ok.get(key[0], True) is False:
            continue
        if key not in now:
            if _said(f)[:10] <= today:          # a card ends on its day; the source drops it then
                continue
            again = next((by_name[(key[0], n.strip().lower())] for n in (f.get('fighter1'), f.get('fighter2'))
                          if not is_placeholder(n) and (key[0], n.strip().lower()) in by_name), None)
            if again:
                changed.append(_line(f, today, now=f"{again.get('fighter1')} v {again.get('fighter2')}",
                                     now_date=_said(again)[:10]))
            else:
                left.append(_line(f, today, kept=key in kept_pairs, held=key in held_pairs,
                                  card_listed=bool(fight_store._card_marks(f) & cards_now)))
        elif _said(now[key]) != _said(f):
            moved.append(_line(now[key], today, was=_said(f), now=_said(now[key]),
                               shown=f"{now[key].get('date')} {now[key].get('time')}",
                               hand_checked=bool(now[key].get('source_start'))))
    if before:
        new = [_line(f, today) for key, f in now.items() if key not in was and ok.get(key[0], True) is not False]
    fixes = (_correction_states(after, corrections, today) + _kept_states(after, kept, today)
             + _held_states(after, today) + _removed_states(after if listed_raw is None else listed_raw, removed, today)
             + _override_states(after, overrides))
    order = lambda x: (not x['main'], x['days_out'] if x['days_out'] is not None else 9999, x['fight'])
    report = {'at': datetime.utcnow().strftime('%Y-%m-%dT%H:%M:%SZ'), 'today': today,
              'counts': {s: sum(1 for k in now if k[0] == s) for s in ('Boxing', 'UFC')},
              'left': sorted(left, key=order), 'changed': sorted(changed, key=order),
              'moved': sorted(moved, key=order), 'new': sorted(new, key=order),
              'fixes': fixes, 'sources_ok': ok}
    report['look'] = look(report)
    return report


def look(report, quiet=None):
    """The lines a person should read, each with a key so it is sent once."""
    out = []
    for x in report['left']:
        if x['main'] and x['days_out'] is not None and x['days_out'] <= NEAR_DAYS:
            what = ('The source no longer lists it; it is kept by hand.' if x.get('kept') else
                    'The source no longer lists its card. The card is held on the site until its day; if it is '
                    'cancelled, add it to removed_fights.json.' if x.get('held') else
                    'The source took it off its card and it is off the site; the rest of the card is still listed.'
                    if x.get('card_listed') else
                    'The source no longer lists it and it is off the site. Cancelled, or dropped while on?')
            out.append({'key': f"left|{x['sport']}|{x['fight']}|{x['date']}",
                        'text': f"{x['fight']} ({x['date']}, {x['days_out']} day{'' if x['days_out'] == 1 else 's'} out): {what}"})
    for x in report.get('changed', []):
        if x['main'] and x['days_out'] is not None and x['days_out'] <= NEAR_DAYS:
            when = '' if x['now_date'] == x['date'] else f" on {x['now_date']}"
            out.append({'key': f"changed|{x['sport']}|{x['fight']}|{x['now']}|{x['now_date']}",
                        'text': f"{x['fight']} ({x['date']}) is now {x['now']}{when} at the source."})
    for x in report['moved']:
        if x['main'] and x['days_out'] is not None and x['days_out'] <= NEAR_DAYS:
            tail = (f"The hand-checked {x['shown']} still shows." if x['hand_checked'] else f"The site now shows {x['shown']}.")
            out.append({'key': f"moved|{x['sport']}|{x['fight']}|{x['now']}",
                        'text': f"{x['fight']}: the source moved it from {x['was']} to {x['now']}. {tail}"})
    for x in report['fixes']:
        if x['kind'] == 'correction' and x['state'] == 'not applied':
            out.append({'key': f"lapsed|{x['card']}|{','.join(x['source_says'])}",
                        'text': f"{x['card']}: the hand-checked time no longer applies. The source now says "
                                f"{', '.join(x['source_says'])}; the correction expects {', '.join(x['expects'])}."})
        if x['kind'] == 'kept card' and x['state'] == 'source lists it again':
            out.append({'key': f"relisted|{x['card']}",
                        'text': f"{x['card']}: the source lists it again, so the hand-kept entry does nothing and can go."})
        if x['kind'] == 'removed fight' and x['state'] == 'not listed anyway':
            out.append({'key': f"unlisted|{x['card']}|{x['date']}",
                        'text': f"{x['card']} ({x['date']}): the source no longer lists it, so the removal does nothing and can go."})
        if x['kind'] == 'time override' and x['state'] == 'matches no fight':
            out.append({'key': f"override|{x['card']}", 'text': f"Time override {x['card']} matches no fight."})
    for sport, days in (quiet or {}).items():
        limit = QUIET_DAYS.get(sport)
        if limit and days is not None and days >= limit:
            out.append({'key': f"quiet|{sport}|{days // limit}",
                        'text': f"The {sport} source has listed no new card for {days} days. Cards announced since then are not on the site."})
    return out


def text(report):
    """The report as plain text: the email body and the admin's summary."""
    lines = [x['text'] for x in report.get('look', [])]
    for name, title in (('left', 'Left the source before their day'), ('changed', 'Opponent or date changed'),
                        ('moved', 'Moved at the source'), ('new', 'New')):
        items = report.get(name) or []
        if not items:
            continue
        mains = [x for x in items if x['main']]
        lines += ['', f"{title}: {len(items)} fights, {len(mains)} main events"]
        for x in mains[:25]:
            extra = (f" {x['was']} -> {x['now']}" if name == 'moved' else f" -> {x['now']} ({x['now_date']})" if name == 'changed'
                     else ' (kept by hand)' if x.get('kept') else ' (held)' if x.get('held') else '')
            lines.append(f"  {x['date']}  {x['fight']}{extra}")
    held = [x for x in report.get('fixes', []) if x['state'] in ('not applied', 'source lists it again', 'matches no fight',
                                                                  'not listed anyway')]
    if held:
        lines += ['', 'Hand fixes that do nothing now:'] + [f"  {x['kind']}: {x['card']} ({x['state']})" for x in held]
    return '\n'.join(lines).strip()


def load():
    try:
        import json
        with open(REPORT_FILE, 'r', encoding='utf-8') as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except FileNotFoundError:
        return {}
    except Exception as e:
        logger.error(f"schedule_changes.json could not be read: {e}")
        return {}


def record(report, send=None):
    """Store the report and email the lines not sent before. Never raises:
    a report must not be able to stop a scrape from saving."""
    try:
        state = load()
        now = report['at']
        last_new = dict(state.get('last_new') or {})
        for sport in ('Boxing', 'UFC'):
            if sport not in last_new or any(x['sport'] == sport and x['main'] for x in report['new']):
                last_new[sport] = now
        quiet = {s: (datetime.fromisoformat(now[:19]) - datetime.fromisoformat(last_new[s][:19])).days
                 for s in last_new if report.get('sources_ok', {}).get(s, True)}
        report['quiet_days'] = quiet
        report['look'] = look(report, quiet)
        notified = list(state.get('notified') or [])
        fresh = [x for x in report['look'] if x['key'] not in notified]
        reports = list(state.get('reports') or [])
        if report['left'] or report['changed'] or report['moved'] or report['new'] or fresh:
            reports = (reports + [report])[-KEEP_REPORTS:]
        sent = False
        if fresh:
            if send is None:
                import alerts
                send = alerts.send
            body = '\n'.join(f"- {x['text']}" for x in fresh) + '\n\n' + text(dict(report, look=[]))
            sent = bool(send(f"[fightschedule.live] {len(fresh)} schedule change(s) to look at", body.strip()))
            notified = (notified + [x['key'] for x in fresh])[-KEEP_NOTIFIED:]
        _runs.write_json_atomic(REPORT_FILE, {'latest': report, 'reports': reports, 'notified': notified,
                                              'last_new': last_new, 'last_email': {'at': now, 'sent': sent} if fresh
                                              else state.get('last_email')})
        if fresh:
            logger.warning(f"Schedule changes to look at ({len(fresh)}): " + ' | '.join(x['text'] for x in fresh))
        return report
    except Exception as e:
        logger.error(f"schedule report failed: {e}", exc_info=True)
        return report
