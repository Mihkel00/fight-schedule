# Mistakes log

Read this at the start of every session (CLAUDE.md requires it). Each entry
has a root cause, not just what went wrong. Add an entry whenever the owner
points out a mistake or one is discovered — before fixing it.

---

## 2026-12-26 — Every upcoming fight lost its preview when the check got stricter

**What happened:** The merge that corrected the Horsens preview raised
`CHECK_VERSION`, so every stored preview of an upcoming fight had to be written
again. The replacements did not arrive, because the Anthropic account was out of
credit; the newest stored preview is from 18 November. I then told the owner that
27 of 27 upcoming fight pages had lost their preview. That was wrong too: most
had never had one. Of the four stored previews that still matched a page, one came
back with the fix, the false Horsens one is meant to stay hidden, and at most two
were lost.

**Root cause:** A preview due for rewriting was hidden at once, so the page
depended on the model answering at that moment. I raised the version without
first checking that the model was answering on the live site, and nothing
could have told me: a failed call was written only to the server's log.
The wrong count came from looking only after the deploy, with nothing from
before it to compare with.

**Rule:** Never take down stored content before its replacement exists. Test
the old one against the new rules and keep showing it if it passes. A step that
depends on an outside service gets a state that can be read from outside, and
that state is read before the step is relied on. "Lost" is said only of what
was there before: take the count before the deploy.

## 2026-12-26 — A preview called a fighter the champion in a fight for a vacant title

**What happened:** The page of Janibek Alimkhanuly vs Jacob Bank (23 January)
said "Champion Alimkhanuly defends super middleweight title against undefeated
challenger Bank". The title is vacant. Alimkhanuly held middleweight titles
and gave them up to move a class up. Found while checking the page by hand.

**Root cause:** `_current_champion` in previews.py took "his last fight won or
kept a title" to mean "he is the champion now", and never compared that
title's weight with this fight's. The check caught "former champion" said of a
champion, but not the opposite, so nothing looked at whether "champion" and
"defends" were true.

**Rule:** A fact worked out from history (champion, unbeaten, ranked) is
checked against the fight it is used for, and a check on a claim covers both
directions: said when untrue, and denied when true.

**Found later the same day:** the correction only covered the page before the
fight. A finished fight shows its stored preview unchecked, so the false text
would have come back on 24 January. A wrong text is followed through every state
its page can be in (before, on the day, after), not only the one looked at.

## 2026-12-26 — The schedule report said a hand-checked time had lapsed when it had not

**What happened:** From the first run of the Wikipedia backup on 23 December,
the admin's Schedule Changes said the checked times of UFC Fight Night:
Salkilld vs. Saint Denis no longer applied. They did: visitors saw the right
times. The backup had added one bout (Tuivasa v Diniz) with no time, and the
report took "no time" for a new time from the source. The line would also have
been emailed, had alerts been on.

**Root cause:** The backup made a kind of fight the site had not had before, a
bout with no time on a card that has times. I tested that the pages, feeds and
markup took it, but not what the report says about it: my test only asked
whether the report listed the new fights, and I never read its output.

**Rule:** When a change brings in data of a new shape, run every reader of
that data on it, the admin's reports and alerts included, and read what they
say, not only that they ran.

## 2026-12-21 — Named the wrong fight as the cause of the 28 November traffic spike

**What happened:** On 30 November I told the owner that the 28 November spike
(1,573 page views, 1,001 pages seen) was "most likely Kabayel vs Hysa". Google's
November report shows it was Mikkel Kessler vs Bernard Joseph: 920 of the
month's 1.3K search clicks went to that one page, and 764 came from Denmark.

**Root cause:** I matched the date of the spike to the biggest name I knew on
that weekend's schedule, and never checked which page the visits went to. The
`usage` numbers are per page type, not per fight, so they could not answer it,
and I did not say so. "Most likely" made a guess read as a finding.

**Rule:** A cause for a traffic change is named only from per-page data (Search
Console's Pages report). Without it, the answer is "unknown until we see the
page report", not the biggest fight on the date.

## 2026-12-09 — Search engines were told an estimated start as an exact one, and a cancelled fight as a missing page

**What happened:** Two things the event pages tell search engines were
checked against Google's own documentation on 9 December, after the owner
asked whether the day's schedule fixes helped search. (1) The event markup
(`structured_data.py`) wrote every clock time as an exact `startDate`. The
site knows which times are estimates (`time_estimated`: every time
boxingschedule.co gives, and every venue guess) and says "around" on the
page, but the markup ignored the flag: 26 of the 37 coming boxing main
events that day were sent as exact, 9 of them as `T00:00:00Z`. (2) A fight
that is off had no page: taken out of the schedule, its address answered
404, and every page's markup said `EventScheduled` whatever happened.
Found by reading, not from a report: there is no Search Console data in
this repo, and nothing shows a visitor or a ranking was affected.

**Root cause:** The markup was built before the site told estimates from
checked times, and was not revisited when `time_estimated` arrived. And
the schedule had one way to say a fight is off: absence. A page that is
absent cannot say why.

**Rule:** What the markup claims is no more than the page claims. An
estimated start goes out as the day alone (Google's Event guidelines: "If
you don't know the hour for the start time, don't specify a granular
hour"), the day being the US Eastern one the page's title already uses. A
fight a person has confirmed off (`removed_fights.json`, status
`cancelled` or `postponed`) keeps its address: the page answers 200, says
so, and its markup says `EventCancelled` or `EventPostponed` with the date
and place it had (same guidelines: "keep all values as the same as they
were before the cancelation, and update the `eventStatus`"). A fight the
source merely stops listing is still a 404: the site does not know why it
went. Both guidelines were read on 9 December 2026 at
developers.google.com/search/docs/appearance/structured-data/event.

## 2026-12-09 — A card the source stops listing leaves the site, on or off

**What happened:** On the morning of 9 December boxingschedule.co changed its
page: 171 fights where it had 59. Lopez v Garcia and Valle v Fortunato, both
called off, were gone from it, and so was Bivol v Smith (12 Dec,
Ekaterinburg, five bouts), which is on: DAZN (7 Dec) and The Independent
(9 Dec) both carry it. The source gave Fury v Joshua a new time as well
(17:30 for 19:00), so the hand-checked 23:00 no longer applied. Found before
it reached a visitor, by running the pipeline on the new page on a local
copy: the next scrape would have dropped a world title card three days out
and put the week's biggest fight back at an estimate.

**Root cause:** The list of coming boxing is whatever one source lists at
the last scrape. A fight is carried forward only when a scrape *fails*; a
scrape that works and lacks a card is read as "the card is off". The source
drops cards for its own reasons and says nothing, so "not listed" and
"cancelled" are one signal. And a hand-checked time was tied to one source
value, with nothing to say when it stopped matching.

**Rule:** "Not listed" is not "cancelled", so the site does not treat it as
such in fight week. A whole card that leaves the source within 7 days of its
date is held on the site until its day (`fight_store.hold_dropped_cards`),
and the report says so; a bout that leaves a card the source still lists is
the source editing the card, and goes. Replayed over the 80 saved pages of
19 November to 9 December, that holds three cards (Yabuki v Fajardo, Odiase
v Perez, Bivol v Smith: all three on) and lets two go (Lopez v Garcia, off;
Cuervo v TBA, opponent named). Only a person can say a fight is off:
`removed_fights.json` takes it down, held or listed, with who says so. A
card further out that the source drops while it is on is kept by hand in
`kept_cards.json`, with who says it is on and the day that was read; the
source wins the moment it lists any bout of it again. A hand-checked time
outranks the source's estimate, including the next estimate: it yields only
to a time the source does not call an estimate, or to another day. Every
scrape writes down what the source changed and which hand fixes still hold
(`schedule_report.py`): a main event that leaves or moves inside two weeks,
a card that is being held, and a correction that stops matching, are sent
to the owner once and shown in the admin. A change the site cannot judge is
said, not swallowed.

## 2026-12-09 — The admin's time override asked for a time the site cannot read

**What happened:** The "Time Overrides" form in the admin says to enter the
time "as you want it displayed (e.g. 9:00 PM ET)". The site stores a time as
24-hour UTC and reads the first five characters. Typed as the form says, a
9 pm ET fight showed "4am ET / 9am UK", and the calendar feed carried
`DTSTART:20261219T900 PM ET00Z`, which is not a date. Nothing checked what
was typed. An override on an estimated time left "Estimated" beside it, and a
matchup spelled differently from the site's did nothing and said nothing.
Found on 2026-12-09 on a local copy, when the owner asked whether the
override works; the live file was empty, so no visitor saw any of it.

**Root cause:** The form was written on 2026-09-13, when times were shown as
typed; the times became UTC later and the form, its hint and
`apply_time_overrides` were not looked at again, because nothing tested them:
no test set an override and read a page. A value typed by hand went into the
cache with no check at either end, where every scraped value is parsed.

**Rule:** A value typed by a person is checked where it is typed and again
where it is used, and the form's hint is tested against what the site reads.
A tool that can do nothing (no fight by that name) says so. When a stored
format changes, every way a value gets into the store is on the list, the
admin's forms included.

## 2026-12-09 — The source's estimated start times were shown as firm, and nothing checked a time

**What happened:** boxingschedule.co labels every start time "Estimated event
start" and fills it from a template (7 pm ET for a US card, 7 pm UK for a UK
one). The site showed those as firm times. Fury v Joshua (11 Dec) stood at
19:00 UTC; the main card is 23:00 and the ring walks 01:00. Lara v Tszyu had
no time at the source, and the venue guess put it on Saturday evening on the
Gold Coast; it is Sunday at noon there, 16 hours later. Of six cards checked
against the broadcaster or promoter, five were off, by 1 to 16 hours. (The
sixth, Lopez v Garcia, was first counted as off too. That set the arena's
first fight, 6 pm ET, against the source's 7 pm ET; the broadcast's start was
never found, and three sites give three times.) Two
UFC cards (Sydney 6 Feb, Cleveland 13 Feb) were three hours early because
ESPN's feed is. Found on 2026-12-09 when the owner asked for the times to be
checked against two other data sources.

**Root cause:** The parser took the clock time from the card and dropped the
word in front of it. "Estimated" has been on the page since at least the
2 October fixture, and the 2026-09-29 comment in the parser quotes the label
and then sets `time_estimated = False`. A time was treated as one value when
the source gives two: the time and how sure it is. And no time, from either
source, was ever compared with the broadcaster's, so a template and a stale
feed both looked like data.

**Rule:** A value is read together with the source's own qualifier
("estimated", "approx.", "TBC") and the qualifier is kept and shown. Before a
big card, its time is checked against the broadcaster or promoter. A
hand-checked time goes in `time_corrections.json` with the source value it
replaces and where the right one came from, so it stops applying when the
source changes and can be read by the next person. A venue guess is never
better than "estimated", and can be a day out.

## 2026-12-08 — Amateur, boxing and kickboxing records were shown as the fighter's record

**What happened:** Ignacio Bahamondes (18-7 in MMA) was shown as 35-0-1, his
amateur kickboxing record. Amanda Serrano (50-4-1 as a boxer) was shown as
2-0-1, her MMA record. Geoff Neal, Bo Nickal, Benoît Saint Denis, Chase
Hooper, Karolina Kowalkiewicz, Anthony Pettis and Demsey McKean were wrong the
same way, and Charles Johnson and Chidi Njokuani carried draws from their
boxing and kickboxing records. 51 of 482 stored profiles had a record that
disagreed with the last line of their own fight list (some of those are only
one fight behind). The AI previews are written from these records. Found on
2026-12-08 while comparing the tale of the tape with another data source; it
had been live since the profiles were built.

**Root cause:** A Wikipedia infobox can hold several record blocks, each under
its own heading ("Mixed martial arts record", "Professional boxing record",
"Kickboxing record", "Amateur record"), in any order. The parser skipped the
headings and read every "Wins" / "Losses" / "Draws" / "Total" row into the same
fields, so a later block overwrote an earlier one, and a block with no
"Losses" row left the other block's losses in place. It was written from
fighters with one record block and never run on a fighter who had competed in
a second sport. Nothing compared the record with the fight list beside it,
which had the right numbers all along.

**Rule:** A value read from a labelled row belongs to the heading it sits
under; the parser reads the heading and takes only the block for the fighter's
sport, and shows no record when that block is missing. A parser for a page
that can repeat a label is tested on real pages that do repeat it (a second
sport before and after, an amateur block, a heading with a footnote). When the
parser changes, stored profiles read by the old one are fetched again
(`PARSER_VERSION`), as negative entries are after a resolver change.

## 2026-11-17 — A footballer's article was accepted as boxer Eric Sanchez

**What happened:** The new rule for articles under another title accepted
"Érick Sánchez" for the boxer "Eric Sanchez". The check was "same surname and a
fight-record table", and a table was recognised by "Result" and "Opponent"
columns. A footballer's international-goals table has both. Found in the first
production run, before the photo job took his picture.

**Root cause:** The "is this a fighter's page" test was designed from fighter
pages only and never run against a page it should reject other than the one
known film. "Result + Opponent" describes any sport's results table.

**Rule:** A test that accepts identity must be tried against near-misses from
other sports before it ships. A fight record needs a fight-only column
(method / type / round). After a resolver change, check the first production
results for wrong positives, not only for the expected new finds.

## 2026-11-17 — A refused Wikipedia request was saved as "no article" for a week

**What happened:** While checking fighters without a profile, Wikipedia
answered "429 too many requests" to about half the lookups. The resolver
catches every error and returns None, the same value it returns for "no such
article", and the fetcher does the same. The profile job then saves the
fighter as having no article and does not look again for seven days. A
fighter with a real article can therefore lose their tape and photo for a
week because of one busy minute, and nobody sees it, because the result
looks like a normal miss.

**Root cause:** "The lookup failed" and "the answer is no" were folded into one
return value for convenience, and the job's 0.3 s pause was never compared
with Wikipedia's rate limits.

**Rule:** A lookup that fails says so (an exception), separately from "not
found". A job that caches negatives stores one only for a real "not found";
on a refusal it keeps what it had and stops the run, and it paces requests
well inside the source's limits.

## 2026-11-17 — Letters like "ł" were deleted, so Michał Cieślak had no profile

**What happened:** The source spells "Michal Cieslak"; the Wikipedia article is
"Michał Cieślak (boxer)". The name normaliser removes accents by splitting a
letter into base + accent, but "ł" (like ø, đ, ß, æ) is a letter of its own
with no accent to split off, so it was deleted: "micha cieslak" never equalled
"michal cieslak". Found while reviewing every upcoming fighter without a
profile.

**Root cause:** The 2026-10-31 fix for apostrophes was tested only on
punctuation; nobody listed the letters that Unicode decomposition does not
handle.

**Rule:** Name comparison maps the non-decomposing Latin letters (ł ø đ ß æ
œ ı þ ð) to ASCII. Stored keys stay as they are, because changing them would orphan saved profiles and photos. The resolver test covers these letters.

## 2026-10-31 — Christian Mbilli had no tale of the tape or photo on his Canelo fight day

**What happened:** The boxing source spells the name "Christian Mbilli"; the
Wikipedia article is "Christian M'billi". The profile job compared the two
after a normalisation that turns an apostrophe into a space, so "mbilli" never
equalled "m billi", the article counted as missing, and the fight page of the
biggest boxing card of the month had no tape and no photo. The owner found it
by opening the Wikipedia page himself. The "no article" result was then kept
for a week, so even a fixed resolver would not have retried him.

**Root cause:** The name comparison was built for diacritics and case, and
tested on names where sources and Wikipedia agree on punctuation. Apostrophes
and hyphens are exactly where sources disagree (O'Malley / OMalley,
M'billi / Mbilli), and nobody listed the fighters whose lookup returned
nothing to see whether the misses looked real. A negative cache with no
version means a resolver fix only takes effect after the cache expires.

**Rule:** Compare names ignoring punctuation and spacing as well as case and
diacritics. When the resolver changes, negative cache entries from the old
resolver are retried on the next run. Periodically list the fighters without
an article and check the ones with punctuation or a big-fight context by hand.

## 2026-10-14 — No gap between the first two fights of the same day (phone)

**What happened:** On phones, the first and second fight cards of a day
touched with no gap. Later cards had their 8px gap. The owner spotted it after
the build was pushed. It was already in the approved mock and in every review
screenshot.

**Root cause:** `.day > .ev:nth-child(2 of .ev) { margin-top: 0 }` was meant to
remove the margin of the first card under the day heading, but "2 of .ev"
counts only cards, so it hit the second card. Nobody inspected a day with
several cards closely, and the automated checks measured overflow and
contrast, never the spacing between repeated items.

**Rule:** Check repeated items in a group with at least three items: the gap
between the 1st and 2nd item must equal the gap between the 2nd and 3rd. The
browser checks measure it.

## 2026-10-14 — The poster's card-wide link still failed on phones, tablets and real clicks

**What happened:** The fixed card-wide link (whole poster opens the fight page)
still missed the photos on phone and tablet, where the photos sit above the
link's containing block. On desktop a real mouse click or tap also failed:
`.btn:active { transform: scale(.97) }` made the button the containing block of
its `::after` between mouse-down and mouse-up. Both were found while building
the redesign into the site, after the earlier check had reported "works".

**Root cause:** The hit area was checked with `elementFromPoint` at rest and at
the breakpoint that had just been fixed. Each breakpoint has its own containing
block, and states that exist only during interaction (`:active`, `:hover`,
`:focus`) can change it too.

**Rule:** Card-wide links are tested with real input (mouse click and touch tap
on the photo, names and time) at phone, tablet and desktop widths, asserting
that the link is followed and the tap counted. The anchor gets no transform or
filter in any state (tests/test_site_behaviour.py; checks/browser_checks.py).

## 2026-10-14 — Taps whose text contained "&" or brackets were never counted

**What happened:** Footer taps such as "Privacy & cookies" (and in the
redesign "UFC events (.ics)") were sent with their raw link text. /api/t drops
a tap whose detail fails `usage._DETAIL`, so those clicks were silently lost,
before the redesign too.

**Root cause:** The page's tap code and the server's validation were each
tested only against themselves, never together.

**Rule:** Every tap the page can send is checked against `usage.valid_tap` in
the browser checks, and a test checks every tap name in site.js is in
`usage.TAP_NAMES`.

## 2026-10-14 — A fight page said "starting now" next to "Yesterday" after the card ended

**What happened:** From the end of the live window until midnight UTC, the
redesigned fight page kept its upcoming layout, countdown and Watch button, and
showed "starting now". Found by the QA review before anything shipped.

**Root cause:** Time states were checked before the start and during the
fight, never in the gap between the live window and the store's `is_past` flag,
which is only set after the UTC day ends.

**Rule:** Every time-dependent state is checked at each boundary: before the
start, at it, live, just after the live window, either side of midnight UTC,
and with a result (tests/test_fight_pages.py
`test_time_states_at_every_boundary`).

## 2026-10-14 — The approved photo treatment broke on production photos and wider layouts

**What happened:** On the wider fight-page poster, small files (Puello,
Rahman, Zaren) sat in a framed box, Shea's blurred fill read as a grey slab (a
rejected pattern), and some round face crops showed a grey band. The mocks had
only been checked on their own sample photos at their own widths.

**Root cause:** A treatment approved on a handful of photos at one width was
reused at other widths and on every production photo without looking again.
The 1.25x size cap, a quality guard, silently broke the approved rule that
each photo fills its half.

**Rule:** Before shipping a photo treatment, or moving it to a new width,
render every live photo at every layout width as a brightened contact sheet
and look at each tile. Crop and zoom formulas get unit tests at their
extremes (faces at a file's edge, maximum zoom).

## 2026-10-14 — Redesign build: three near-misses caught before commit

**What happened:**
- Adding design.py to app.py's `_OWNED` registry made `app.surname` silently
  switch to design's version (the last module wins).
- An ad-hoc script imported the app against the shared live-data copy without
  the frozen clock. The app tried to scrape boxingschedule.co and wrote a
  stray file into the copy.
- `photo_meta()` can start background measuring, and the new tests raced with
  a job they had not started.

**Root cause:** Each time, something treated as a pure read or a plain list
had a side effect or silent override.

**Rule:**
- Names owned in app.py are unique across modules (a test enforces it).
- Any script that imports the app against live data freezes the clock and
  patches `pipeline._refresh_cache` (as serve_design.py does).
- A read path that can start background work has a switch that tests turn
  off by default.

## 2026-10-14 — The landing mock's "whole card is the Fight card link" never worked on desktop

**What happened:** In the hybrid landing mock, the hero cards were meant to be one
link to the fight page (the Fight card button's `::after` covering the card). On
desktop and tablet a click on the photos, names or time did nothing: the button's
`backdrop-filter` made the button itself the containing block of its `::after`,
so the hit area was only the button. Found in round 9 while checking the new
single-fight layout.

**Root cause:** The check measured the `::after` against the containing block I
assumed (the element's offsetParent) instead of asking the browser what a click
reaches. `filter`, `backdrop-filter`, `transform` and containment all change the
containing block, and a size computed from my assumption cannot see that.

**Rule:** Hit areas are tested with `document.elementFromPoint` at real points
(photo, name, time, button), never with computed box sizes. Any card-wide link
built from a pseudo-element gets that check after every CSS change to its
ancestors or to the button.

## 2026-10-14 — Sent a hero with oval "cameo" photo masks and called it sharp

**What happened:** In the two-fight hero each photo was cut out with an oval
or blob vignette on a grey slab, heads floated with shoulders chopped off,
and the names had a dark halo box. I sent the screenshot as "photos fill the
cards and look sharp". The owner asked what was up with the masking. Oval
vignettes had already been rejected by the reviewers two rounds earlier.

**Root cause:** I judged the screenshot at a glance, at normal size, on a dark
image where soft mask edges barely show. And the list of rejected patterns
(oval vignettes, clip-art silhouettes, ring-rope art, kickers on photos) was
not carried into the new brief, so the builder solved "hide each photo's
background" the same rejected way.

**Rule:** Before sending any photo treatment, inspect a 2x crop brightened 2-3x,
where mask edges, halos and seams show. Every design brief repeats the full
list of patterns the owner or reviewers have already rejected.

## 2026-10-14 — Removed most fighter photos while cleaning up duplicates

**What happened:** In the "one coherent page" rebuild I deleted the big-fight
photo tiles (they repeated table rows) and limited faces to a handful of big
fights, on desktop and phone. The page lost most of its photos. The owner,
who chose the photo poster look, asked "what happened to the images?". My
report mentioned the removals only as tidy-ups, not as "most photos are gone".

**Root cause:** I applied a design rule (no repeats, one consistent emphasis)
without weighing it against what the owner had said he values most, the
fighter photos. I also described the change by its mechanism ("tiles section
is gone") instead of by what a visitor sees ("the page has almost no
photos").

**Rule:** Before removing or shrinking something the owner has said he likes,
state the trade-off in visitor terms and ask, or keep it in another form.
Describe every change by what the visitor sees, not by the component removed.

## 2026-10-14 — Fixed the duplicate table but left a duplicate control (nav + sport toggle)

**What happened:** After the owner pointed out the two schedule tables, I
merged them and sent the page back. It still had the top navigation (UFC,
Boxing) and an All / UFC / Boxing toggle right under it doing the same job,
and a hero with large empty areas around small centred photos. The owner had
to point both out.

**Root cause:** I fixed the one instance the owner named instead of the class
of problem. "Two things doing the same job" should have triggered a sweep of
the whole page for every duplicate (controls, labels, lists, meta lines), and
I passed the agent's screenshots on without looking at the page as a whole
myself.

**Rule:** When the owner points out one flaw, search the whole page for every
other instance of the same kind before replying. Before sending any design,
look at the full page myself and list what repeats, what is empty and what is
off the shared alignment.

## 2026-10-14 — Redesign mock put two different schedule tables on one page

**What happened:** The combined landing I had built (from three judged
concepts) showed upcoming fights twice over in two formats: a "This week"
board with day columns, then a "Coming up" timetable with rows. The owner
found it confusing. The board also contradicted itself ("Thu 15 · No fights"
next to a fight labelled "Thu night").

**Root cause:** I took the judges' "best section from each concept" verdict
and stacked the winners without checking the result as one page. Scoring
sections separately rewards each part on its own and says nothing about
whether the parts belong together; one judge had even flagged "two list
systems on one page", and my brief kept both anyway.

**Rule:** After combining parts from different designs, review the whole
page as a visitor would. One kind of information gets one format per page.
A section-by-section score is never the final check.

## 2026-10-11 — The app.py split moved load_dotenv() below an import that reads env vars

**What happened:** The split tool regenerated each module's imports at the top
of the file. In core.py that put `from admin_setup_simple import setup_admin`
above the `load_dotenv()` call, but admin_setup_simple reads ADMIN_PASSWORD
and ADMIN_PASSWORD_HASH when it is imported. With a local .env file the
password in it would be ignored and the built-in default used. Production
was not affected (Railway sets real environment variables and .env is not
deployed). Found by the static safety check after the merge; the byte-for-byte
page comparison could not see it because it set the variables directly.

**Root cause:** I treated imports as side-effect free and hoisted them above
a statement whose position mattered. My parity test fed configuration the
same way in both versions, so it could not catch a difference in *how*
configuration is loaded.

**Rule:** When moving code, statements that change process state
(load_dotenv, env reads, sys.path, monkey patches) keep their position
relative to every import after them. Configuration paths get their own test
(here: tests/test_structure.py checks load_dotenv runs before any project
import).

## 2026-10-11 — Search descriptions name the UTC day, not the fight's local day

**What happened:** The fight-page descriptions I wrote in PR #79 use the
fight's UTC date ("Saturday 24 October 2026"). For US evening cards that is
the next day: UFC 332, a Saturday-night card, reads "Sunday 4 October" in
search snippets. Found by the code assessment on 2026-10-11.

**Root cause:** I formatted the stored date (UTC) as if it were the event's
local date, and checked the wording and lengths but not the date against
when and where the event actually happens.

**Rule:** Any date shown as text without a time zone (titles, descriptions,
headings) is the event's local date at the venue, or says "UTC". Test it
with a US evening card that crosses UTC midnight.

## 2026-10-09 — A script's watch-link clicks counted as "real"

**What happened:** The click stats showed 14 "real" watch clicks on
7 October, against about 6 in the previous ten days. None of them had a
matching watch tap, and only 5 pages were seen (5+ visible seconds) that
whole day. In a real browser, one tap on a watch link records both a tap
and a redirect click, so these came from something requesting the /go/
links directly with a browser user agent, a language and a Referer header.

**Root cause:** "Real" was defined by request headers (no bot user agent,
Accept-Language, Referer from our site). All three are free to fake, so the
definition held only until a script sent them. I set it after one bad day of
data and did not cross-check it against a signal a script can't easily fake.

**Rule:** A "real person" metric needs evidence from the page itself (the
page's script ran, or the page was on screen), not just headers. When two
counters disagree (redirect clicks vs taps), trust neither until the gap is
explained.

## 2026-10-06 — The preview check let a wrong number through on day one

**What happened:** The first live grounded previews included "Four-inch reach
advantage at 81 inches versus 73" (it is 8) and "8 title defenses" (our data
says 8 title *wins*). The check passed both.

**Root cause:** I tested the check against the two errors I already knew
about, and whitelisted 0–5 as "probably rounds", so any small number, or one
the model calculated itself, went unchecked. A check written only from known
failures misses the next kind.

**Rule:** Before calling a checker done, read a batch of real outputs
(10 or more) by hand against the data, and add a test case for every
miss. Numbers the model may compute (differences) are recomputed by the
checker, never whitelisted by size.

## 2026-10-06 — Said 14 titles would be cut off; measured, it was 2

**What happened:** Asked whether the new page titles were too long, I said
14 of 48 would be truncated in Google and proposed shortening them. That
came from a "55–60 characters" rule of thumb applied to character counts.
When the owner asked whether I had checked our case, measuring each title's
pixel width at Google's display size (Arial 20px, ~600px) showed 46 of 48 fit.

**Root cause:** I answered with a generic SEO rule and presented it as a
finding about our pages, without measuring what the rule is a proxy for.

**Rule:** Claims about our pages are measured on our pages first. When a
rule of thumb stands in for a real limit (characters for pixels), measure
the real limit, or label the answer as a rule of thumb.

## 2026-10-06 — Deploy failed; I named the wrong cause before reading the log

**What happened:** The Railway deploy for PR #77 failed and the old version
kept running. I told the owner "merge to deploy" without checking the deploy
result. Then, without the build log, I presented the AI preview step in the
start command as the likely cause and opened PR #78 for it. The real log
said `railpack prepare exited with an error`: Railway had switched the
service from Nixpacks to Railpack overnight, and the repo still carried the
legacy `nixpacks.toml`. The preview step was a real but separate risk
(`generate_previews.py && gunicorn` stops the server if the script exits 1).

**Root cause:** I treated "merged" as "deployed", and diagnosed from the
code I knew instead of from the failing system's own output. The build had
not even reached our code.

**Rule:** After a merge, confirm the deploy (GitHub deployment status or a
change visible on the live site) before calling it live. When a deploy
fails, get the build/deploy log first and name the failing stage before
proposing a cause; say "unknown until we see the log" rather than guess.
Optional pre-start steps must never be able to stop the server.

## 2026-10-05 — Tests started failing on their own when the calendar moved on

**What happened:** A page test looked for UFC 332 on the homepage. Once
4 October passed, the event moved to Results and the test failed on unchanged
code. CI would have gone red on the next push for no real reason.

**Root cause:** The tests read the real clock while the fixtures are a frozen
snapshot of 2 October. I wrote assertions about "upcoming" and "past" without
pinning "today", so the suite had a built-in expiry date.

**Rule:** Tests run on the fixtures' own day: the clock is frozen in
`tests/conftest.py` to the date the fixtures were captured. A new fixture set
comes with its own frozen date.

## 2026-10-01 — UFC cards showed the opening bout as the main event

**What happened:** After ESPN came back, UFC 332 appeared everywhere as
"McGee vs Nolan" (the first bout) instead of Silva vs Wang, with the 20:00 UTC
opener as its start time and a fight page dated a day early.

**Root cause:** The code took "first non-prelim bout in the list" as the main
event. That only held because the restored data happened to list the main
event first; ESPN lists bouts earliest first and labels every bout "Main
Card". I relied on list order instead of data that identifies the main event.

**Rule:** Identify the main event from the data itself (the bout named in the
event title, else the latest start), never from list position, and derive
main card vs prelims from start times when the source's labels don't
distinguish them. Re-check live pages after a data source recovers.

## 2026-10-01 — Overstated real watch-link clicks (said ~35–62, it was ~2)

**What happened:** I told the owner about 62 clicks "look like real people"
and used ~35 as the basis for an earnings estimate. The live breakdown showed
61 of those 63 had no referrer, i.e. they never came from a page on the site;
only 2 did.

**Root cause:** I filtered by the signals I had (bot user agent, browser
language) and presented the remainder as people without checking the one
signal a real click from our page always carries: the referring page. I
treated "not caught by my filters" as "real".

**Rule:** Count a click as real only when it carries positive evidence of a
visit (referrer from our own site, plus a normal browser). When a number is
the basis for money advice, state how it was derived and its weakest
assumption.

## 2026-09-30 — Boxing cards shown twice (Whittaker–Wallace, Messaudi–Alhambra)

**What happened:** The live site listed several 3 Oct boxing cards twice, each
claiming "+17 fights". The cache held 19 fights twice over.

**Root cause:** boxingschedule.co started listing that weekend's cards in two
blocks on the same page. The UFC scraper removes duplicate matchups; the boxing
scraper and the merge step never did — the code trusted a source to list each
event once. The earlier cards hid it because nothing grouped them per event.

**Rule:** Every source's output is deduplicated by matchup and date before
use, and the merged list is deduplicated again. Never assume a scraped page
lists each item once.

## 2026-09-30 — Homepage filter left the other sport's cards on screen

**What happened:** Tapping UFC hid the boxing day headings but left 10 boxing
cards visible (Boxing left 4 UFC cards). The cards had the `hidden` attribute,
but `.ev { display: grid }` overrode it.

**Root cause:** My browser test asserted `element.hidden`, the flag I had set
myself, instead of what the visitor sees. A test that reads back its own input
cannot fail.

**Rule:** Interaction tests assert visible state (`offsetParent`,
`getComputedStyle`, a screenshot), never the flag the code just set. Any
element that gets its own `display` must also be covered by
`[hidden] { display: none !important }`.

## 2026-09-30 — Selected header pill turned white-on-white after a tap

**What happened:** After tapping UFC or Boxing, the chosen pill became a white
blob with invisible text.

**Root cause:** The JavaScript swapped colour classes but left the
`hover:text-white` class; on phones hover sticks after a tap. I checked that the
filter ran, and took screenshots only *before* clicking, so I never saw the
control after the interaction.

**Rule:** Style interactive state from the element's state (`aria-pressed`,
`aria-current`) in CSS, not by toggling colour classes. Screenshot every
control *after* interacting with it, in a touch emulation as well as desktop.

## 2026-09-30 — Committed after a test that never ran (exit code hidden by a pipe)

**What happened:** I ran `python smoke.py | tail -3 && git commit …`. The
test crashed on import, but `tail` exited 0, so the commit and push went
ahead. (The change was a Markdown file and the test passes on rerun, but the
gate did not work.)

**Root cause:** The `&&` rule was followed in form only: the command before
`&&` was a pipeline, whose status is the last command's (`tail`), not the
test's.

**Rule:** Never pipe a gating test. Write its output to a file, then gate on
the test's own exit code: `python test.py > out 2>&1 && git commit …`, and
read `out` afterwards.

## 2026-09-30 — Portfolio help was engineering-heavy for a product designer

**What happened:** Asked to help a product designer's case study, I drafted a
stack description, an outage post-mortem and technical trade-offs. The owner:
"most of this is very technical and not much UX in there."

**Root cause:** I wrote from what I know best — the code and incidents I worked
on — instead of from the audience: design hiring managers looking for user
problems, decisions, iterations and outcomes.

**Rule:** Before drafting anything for an audience, name the audience and what
they judge; translate technical work into what the user experiences and why it
was decided, and keep implementation detail to a supporting line at most.

## 2026-09-29 — Event pages and landing day headings show the UTC date next to a local time

**What happened:** A New York visitor sees "Sun, Oct 04 • 8:00 PM" for UFC 332:
the time is converted to local, the date is not, so the day is wrong. The
/ufc and /boxing day headings (my Ring-style redesign) group cards by UTC date
too. The homepage converts both correctly.

**Root cause:** I verified time conversion by checking the time text only, and
never loaded a page in a non-UTC timezone until today. The date sits in a
separate element that the event-page script never touches, and I copied UTC
day-grouping into the landing pages without asking which day a US visitor
would expect.

**Rule:** Anything shown with a time is checked in a real browser in at least
two non-UTC timezones (US and Europe), reading the full visible date + time,
not just the element I changed.

## 2026-09-29 — Read "geo" as geographic when the owner meant GEO (LLM findability)

**What happened:** Asked "What about geo", I wrote a full answer about
per-click country tracking. The owner meant generative engine optimisation —
being found and cited by ChatGPT, Claude, Perplexity and AI search.

**Root cause:** I resolved an ambiguous term from the most recent topic
(country routing in affiliate links) instead of the owner's larger goal
(traffic and SEO), and didn't ask one clarifying question.

**Rule:** When a short question uses a term with more than one plausible
meaning in context (GEO, CTR, CAC...), ask which one, or answer the
likelier one in a sentence and confirm, before writing a long answer.

## 2026-09-29 — UFC section went empty: source failure + missing cache defeated both safety nets

**What happened:** At 22:05 a scrape ran with no previous cache available and
ESPN refusing our server. The per-sport fallback carried forward nothing, the
new results archive seeded from nothing, and /ufc showed no fights at all.
Past results were restored from a copy I had; upcoming UFC could not be.
I had also told the owner the next scrape would be ~03:15 — it ran at 22:05.

**Root cause:** Both safety nets drew their data from the cache file, which
admin "Clear Cache" deletes and which a restart-time scrape overwrites. I
tested "cache deleted" and "source failing" separately, never together, and
the archive only protects *past* fights by design. The scrape-time estimate
was a guess from a timestamp I had not verified.

**Rule:** Test failure *combinations* (source down + state lost), not only
single failures. Each source's last known-good data lives in its own file that
no admin action deletes. Don't give the owner a time or number I haven't
checked; say it's an estimate or check it first.

## 2026-09-29 — Results archive has a first-run gap that "Clear Cache" can fall into

**What happened:** The new results archive is only created on the first
*scrape* after deploy. The last backfill reset the cache's timestamp, so that
scrape is hours away, and pressing admin "Clear Cache" before then would
delete the only copy of past results (UFC 331, Sept boxing cards).

**Root cause:** I tested every scrape path (deleted cache, corrupt cache,
concurrent workers) but did not list every code path that writes or deletes
the cache — the admin Clear Cache route and the backfill endpoint both
bypass the scrape, and the backfill's `save_cache` marks the cache fresh.

**Rule:** When changing how a piece of state is protected, enumerate every
code path that writes or deletes it (grep for the file/function), not just the
main one, and check the state on the first run after deploy.

## 2026-09-29 — Recommended and built image sources without checking the rights to use them

**What happened:** I proposed and built UFC.com and ESPN headshots as image
sources, and pulled Wikimedia photos, without saying that UFC.com/ESPN photos
are copyrighted with no licence for re-use, or that Wikimedia photos require
author/licence attribution (and share-alike for our crops). The site shows none.

**Root cause:** I judged sources only on technical merit (accuracy, stability,
"publicly reachable") and treated reachable as usable. The owner had already
said the goal is to earn from the site, which makes rights matter more, and I
still never asked the question.

**Rule:** Every proposal for a new external source (data, images, text) states
its licence / terms-of-use status and what compliance requires, before it is
built. "Public" is not a licence.

## 2026-09-29 — Built a visual change (initials avatars) the owner did not ask for

**What happened:** Replaced the placeholder silhouette on every card and event
page with coloured initials circles. The owner had not asked for it and did
not want it.

**Root cause:** Scope creep dressed up as a suggestion. In a message about
image *sources*, I appended "one non-source suggestion" and then bundled it
into "want me to go ahead with those three?". A yes to a list is not a
decision about a design change nobody has seen. I treated the enthusiasm of
the moment as approval and skipped showing the result before shipping.

**Rule:** Anything a visitor will *see* differently — layout, colours,
components — is proposed on its own, with a description or mock-up, and built
only after an explicit yes to that item. Never bundle a design change into a
list of infrastructure items. When in doubt, build the thing that was asked
for and mention the idea separately.

## 2026-09-29 — Avatar data URIs contained a raw `#`

**What happened:** Server-rendered SVG avatars showed as broken images.

**Root cause:** I kept `#` in the URL-safe set when percent-encoding the data
URI; browsers read `#` as a fragment separator and drop everything after it.
My test checked the SVG decoded correctly, not that it rendered — the same
class of error as testing the wrong layer.

**Rule:** For anything the browser must parse (URLs, data URIs, HTML
nesting), test the artefact as the browser sees it, not the intermediate.

## 2026-09-29 — Redesigned the wrong cards (homepage carousels instead of Featured)

**What happened:** "Make our landing page main event cards like that" meant the
homepage's Featured This Week cards. I changed the UFC/Boxing carousels and
the search results, which were fine, and had to revert.

**Root cause:** I resolved an ambiguous phrase by picking the interpretation
that let me reuse the most code, instead of asking one clarifying question or
looking at which component is literally labelled "main event".

**Rule:** When a request names a UI element ambiguously, name the concrete
component I intend to change and confirm before touching it.

## 2026-09-29 — Admin page reloaded itself every few seconds and lost scroll position

**What happened:** The Review Images page used a whole-page meta refresh for
job progress and full-page form posts for every action.

**Root cause:** I built the admin page with the cheapest mechanism that
worked in a test client, without thinking about a person using it for twenty
minutes at a time. Progress polling and in-place actions were the obvious
requirement for a review tool with 250 items; I only added them after the
complaint.

**Rule:** Admin tools are used for long sessions. Before shipping one, walk
through the workflow as the person doing it: does anything reload, jump, or
require repeating an action many times?

## 2026-09-29 — Stream link inside a card link broke the card layout

**What happened:** Cards on the homepage and landing pages rendered sideways
and broken after I put a "Watch on" link inside them.

**Root cause:** The card is itself an `<a>`; nesting another `<a>` inside it
is invalid HTML and the browser splits the element apart. My tests checked
that the link text appeared in the HTML, not that the HTML was valid.

**Rule:** No interactive element inside a card that is a link. Validate
nesting when adding anything clickable to an existing component.

## 2026-09-29 — Pushed a commit whose test had just failed

**What happened:** The boxing `rsd-event` parser produced a garbage duplicate
bout; the assertion failed, but the commit and push in the same shell command
ran anyway because they were not chained to the test's exit status.

**Root cause:** Convenience batching of test + commit + push in one command
without `&&` between the test and the commit. The test's failure scrolled
past.

**Rule:** Never put a commit in the same command as a test unless the commit
is gated on the test's exit status. Read test output before pushing.

## 2026-09 — Fights finishing on the day were lost from the results archive

**What happened:** UFC 331 and UFC Vegas 121 disappeared instead of staying
as results; the "UFC results" feature therefore never showed anything.

**Root cause:** Carry-forward kept fights dated strictly *before* today,
assuming sources list a card until the day is over. ESPN drops a card the
moment it ends, often hours before UTC midnight. I verified the code path
locally with a scenario that did not include "dropped on the same day".

**Rule:** When relying on an external source's behaviour (what it lists and
for how long), test the edge at the boundary — the event's own day — not just
before and after.

## 2026-08/09 — Boxing source outage went unnoticed for five weeks

**What happened:** The boxing scraper silently returned zero for weeks; with
all-or-nothing validation the whole site went blank.

**Root cause:** No alerting, silent `return []` on parse failure, and
validation that discarded good data when one source failed. Each was a
reasonable shortcut on its own; together they turned a parser break into a
site outage nobody was told about.

**Rule:** A scraper that finds nothing logs *why*; validation is per source;
and failures that persist page the owner.
