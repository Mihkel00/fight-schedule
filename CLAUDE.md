# fightschedule.live — working notes for Claude

**First, read `MISTAKES.md` in full.** It is the log of things that went wrong
in this project and why. Every session starts by reading it, and its rules
apply to all work here.

When the owner points out a mistake, or one is discovered, add an entry to
`MISTAKES.md` *before* fixing it, with:
- what happened (one or two sentences),
- the root cause — the reasoning or process failure, not the symptom,
- the rule that prevents it next time.

## Scope

- Build what was asked. Ideas for anything the owner did not request — and in
  particular anything a visitor would *see* differently — are proposed
  separately and built only after an explicit yes to that specific item.
  Never bundle a design change into a list of other items.
- When a request names a UI element ambiguously, name the concrete component
  before changing it.

## Project facts

- Flask app on Railway; persistent volume at `DATA_DIR` (`/data`).
- Railway builds with Railpack (since 2026-10-06; Nixpacks is gone). Build and
  start settings live only in `railpack.json`, with no Procfile or `nixpacks.toml`. Check a
  change with a local `railpack prepare .` (build from github.com/railwayapp/railpack).
  A merge is not a deploy: confirm the GitHub deployment status or the live site.
- Code layout (since 2026-10): app.py is only the entry point (`gunicorn app:app`);
  the code lives in core, formatting, fight_store, profile_store, pipeline,
  photos, preview_service, seo, site_pages, calendar_feeds, ops, tracking (the
  list and what each holds is at the top of app.py). Modules call each other
  as `module.name`, so a test patches the module that owns a function
  (`monkeypatch.setattr(pipeline, 'scrape_ufc_events', …)`); setting a name
  on `app` raises on purpose. tests/test_structure.py pins every page address.
- Data sources: ESPN (UFC schedule), boxingschedule.co (boxing schedule —
  has redesigned twice; parsers for all three layouts are kept), Wikipedia
  (fighter profiles, results, images), Wikidata and UFC.com (images).
- UFC backup (since 2026-12-23): when a UFC scrape fails (ESPN has answered 403
  to our server since 20 Dec 2026), `pipeline._ufc_backup` reads Wikipedia
  (`scrapers/ufc_wikipedia.py`: "List of UFC events", then every card's article
  in one query) and lays it over the stored cards; the rules are at `merge`.
  Wikipedia has no start times: stored times stay, new bouts and cards have
  none. Bouts it lists carry `wiki_page`, and the UFC pages then credit it.
  Its runs and raw answers are the source `UFC-backup` in the debug API
  (`part=run_log&source=UFC-backup`); `/health` stays 503 for ESPN and shows
  `ufc_backup`. When ESPN answers it takes over whole: a card only Wikipedia
  has then leaves the site. Do not get round ESPN's refusal (other hosts,
  proxies): Disney's terms forbid automated copying.
- Start times: boxingschedule.co calls every time it gives an estimate, and the
  site shows it as one (`time_estimated`). `time_corrections.json` (in the repo,
  not on the volume) holds hand-checked times: each entry names a card, the
  source value it replaces (a time, or `TBA` where the source gave none) and
  the evidence. It keeps applying when the source only changes its estimate
  (same card, same day, and the entry gives that day one start); a time the
  source does not call an estimate, or another day, and the source wins and
  the scrape report says "not applied". The admin's "Time Overrides" (`time_overrides.json`, on the volume)
  sets a time per fight, as 24-hour UTC, and marks it checked; it cannot move
  a date, anything that is not `HH:MM` is refused and ignored, and its list
  says which overrides match no fight.
- AI previews are off since 2026-12-26 (the owner's decision: visitors come for
  times and channels, and the previews kept getting facts wrong). The switch is
  `PREVIEWS_OFF_FROM` in `preview_service.py`: fights on or after that day have
  none, finished ones before it keep theirs. Do not turn it on unasked. Turning
  it on also shows stored texts of fights finished since, the false Horsens one
  included, so clear those first; the Anthropic account has no credit; and the
  homepage's descriptions no longer mention previews.
  How they work when on (`preview_service.py`, checks in `previews.py`): one is rewritten
  when its facts or `CHECK_VERSION` change; until then the stored one stays up
  if it passes the current check. `part=previews` in the debug API shows
  the last error from the model and the state of each upcoming preview: read it
  before raising `CHECK_VERSION`.
- Cards kept by hand: `kept_cards.json` (in the repo) holds a card that is on
  and that the source has stopped listing, with who says it is on and the day
  that was read. `fight_store.apply_kept_cards` adds it after the scrapers'
  checks (it never counts toward a scraper's health) and on every cache load.
  The source wins as soon as it lists any bout of the card again. The source
  cannot report a kept card cancelled: taking the entry out of the file does,
  so a kept card is checked again in fight week.
  It also holds a card the source never listed (Rocky Boxing Night, 29 Jan 2027).
- Extra channels: `extra_channels.json` (in the repo) adds a national channel the
  source does not list (DirekteSport for Horsens, 23 Jan 2027) to the fight page's
  "Where to watch", with the country; matched on sport, date and venue.
- Held cards: a whole card that leaves the source within 7 days of its date
  (`fight_store.HOLD_DAYS`) stays on the site until its day, marked `held`
  (`fight_store.hold_dropped_cards`, in the scrape only). Not held: a bout
  leaving a card the source still lists (same event name, or same venue, on
  the same day), a card whose main-event fighter is listed in another fight,
  and anything from a sport whose scrape failed. The source listing it again
  releases it. Boxing cards are told apart by city and day, so of two cards
  in one city on one day, one dropped is not held.
- Fights that are off: `removed_fights.json` (in the repo) takes a fight
  out of the schedule, whether the source still lists it or the site is
  holding it: the bouts, the day the site showed, who says so, and a
  `status`. `cancelled` (the default) and `postponed` keep the fight's
  address: it answers 200, says so in the "Not on the card" page's
  composition (`templates/fight_off.html`, `site_pages.fight_off_page`),
  carries `EventCancelled` or `EventPostponed` in its markup, and is in the
  sitemap until its day; it is served as long as a result is kept. Such an
  entry also gives `venue`, `location`, and `time` with `estimated`, as the
  site had them. The page is the entry's first bout's; the other bouts'
  addresses, and the names in the other order, redirect to it. `removed`
  is for a listing that was never a fight: no page, a 404. A fight the
  source merely stops listing is not "off": the site does not know why it
  went, and its address is a 404 (or the card is held, in fight week). An
  entry names a day, so a fight put back on another date shows again.
  Applied in the scrape and on every cache load. A held card goes bout by
  bout: list every bout to take it all down.
- Event markup (`structured_data.py`): what it claims is no more than the
  page claims. An estimated start is sent as the day alone, the US Eastern
  day the page's title gives; a checked time is sent as a UTC timestamp;
  every scheduled event says `EventScheduled`. Google's Event guidelines,
  read 9 Dec 2026, are quoted in MISTAKES.md.
- The scrape report: `schedule_report.py` compares each scrape with the
  schedule as it stood and writes `schedule_changes.json` (on the volume):
  fights that left before their day, opponents changed, times and dates the
  source moved, new fights, and the state of every hand fix and held card.
  The lines worth a person's look (a main event within 14 days, a card being
  held, a correction that no longer applies, a removal the source has made
  pointless, a boxing source with no new card for 10 days) are emailed once
  through `alerts.py` and shown in the admin under "Schedule Changes" and in
  the debug API (`part=changes`). It reads; it never changes what is shown,
  and a failure in it cannot stop a scrape.
- Tailwind CSS is built locally and committed (`static/css/styles.css`); the
  deploy does not rebuild it. Rebuild with
  `npx tailwindcss -i static/css/input.css -o static/css/styles.css --minify`
  after any template change that introduces new classes.
- The debug API (`/api/debug/state?token=…`) is the way to see production
  state; the sandbox cannot reach external hosts other than the site itself.
  Source health: `/health` (public, 200/503) and `part=health`, `part=run_log`,
  `part=snapshots`, `part=snapshot&source=Boxing|UFC` (the raw page a source
  sent). Every scrape saves its raw pages under `DATA_DIR/snapshots/` and a run
  record under `DATA_DIR/runs/` (see `runs.py`). A production page that
  parses wrongly is fetched with `part=snapshot` and becomes a test fixture
  before the parser is changed.
- Test with a copy of live data (`part=cache`, `part=profiles`, …) in a
  scratch `DATA_DIR`; never commit files under `data/`.
- Tests: `pytest -q` (tests/, fixtures in tests/fixtures/) must pass before any
  commit — `pytest -q > out 2>&1 && git commit …`, never through a pipe. GitHub
  Actions runs the same suite on every push. When a production page parses
  wrongly, fetch it with `part=snapshot`, save it under tests/fixtures/ with the
  correct expected output, and only then change the parser. Browser checks
  (Playwright, scratchpad `site_browser.py`, `tz_browser.py`) run locally before
  anything that changes templates or JS.
- Tests run with the clock frozen to the fixtures' day (`FIXTURE_NOW` in
  `tests/conftest.py`); a new fixture set brings its own date.
- Commits: gate commit/push on tests passing; never chain them past a test
  without `&&`.

## Parked (agreed to revisit — do not build without the owner's go-ahead)

- **Image rights** (from the 2026-09-29 review): UFC.com/ESPN headshots are
  copyrighted; Wikimedia photos need author/licence credit and share-alike for
  crops. Do not press "Apply new rules" on the image dry run (13 of 18 new
  images are UFC.com) until this is decided.
  Credits (2026-10-05): UFC.com photos show "Photo: UFC"; Wikimedia photos show
  author / licence once `fill_credits()` has fetched them (after each scrape).
  Not credited, origin unknown: ~62 old boxing photos and 9 pasted URLs
  (Google thumbnails, GQ, Fightmag…), which are the ones to replace first.
- **Rotate `DEBUG_API_TOKEN`**: it has appeared in chat and in URLs, and the
  debug API can now write (backfill).
- **Second boxing schedule source**: boxing-schedule.com probed as parseable
  (`events__single` grid); ESPN (bot challenge) and Sky (404) are not usable.
- **Outage alerts** are built but off until `RESEND_API_KEY` and
  `ALERT_EMAIL` are set on Railway.
- **Boxing URLs keep quote characters from nicknames** (e.g.
  `/boxing-event/isaac-“pitbull”-cruz-…`). Fixing `_to_slug` changes URLs, so
  it needs 301 redirects from the old ones.
