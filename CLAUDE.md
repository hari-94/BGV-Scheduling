# BGV Scheduling — housekeeping at Grand Colorado on Peak Eight, Breckenridge

A Streamlit app that turns a morning's room list into cleaning charts, hands each
housekeeper her rooms on a phone, and lets an RQS (inspector) watch and correct the
floor as the day runs. Data lives in Supabase. The team is largely Spanish-speaking,
so the pages they use are bilingual.

Read this before changing anything — it names where things live and, more usefully,
the traps that have already cost a day each.

## Running it

```bash
python -m streamlit run cleaning_scheduler.py --server.port 8502 --server.address 0.0.0.0
```

`.streamlit/secrets.toml` holds `SUPABASE_URL` and `SUPABASE_KEY`. It is gitignored,
so a fresh clone has no database until it is put back. Without it the app runs but
every page shows the connection error.

Tests are throwaway scripts driven by `streamlit.testing.v1.AppTest`, written next to
the code, run, then deleted. They stub `db.*` functions rather than the client, and
several of them read the *real* schedule to test against a real day.

## The modules

| file | lines | what it owns |
|---|---|---|
| `cleaning_scheduler.py` | 6200 | the entry point and most of the app — see the section map below |
| `pages/3_Roster_Import.py` | 1750 | the weekly staff sheet: upload, diff, week/month views, planning |
| `pages/5_My_Rooms.py` | 800 | the phone page: a housekeeper's rooms, and an RQS's whole team |
| `pages/2_Admin.py` | 520 | accounts, sign-in history, and Service Passwords (the agent PCs' logins, via `credentials.py`) |
| `pages/7_Profile.py` | 90 | your own account: changing your password |
| `pages/4_My_Home.py` | 370 | one person's own week, from the staff sheet |
| `fcsolve.py` | 217 | the exact Full Clean solver (OR-Tools CP-SAT) — no Streamlit, testable alone |
| `roster_import.py` | 1600 | the staff sheet parser — no Streamlit, so it is testable alone |
| `db.py` | 710 | every Supabase read and write, 55 functions |
| `i18n.py` + `i18n_es.py` | 830 | the language switch and ~340 Spanish phrases |
| `ui.py` | 370 | the top navigation and shared chrome -- the menu in its own container, the same on every page |
| `fresh.py` | 50 | reloads `i18n` and `ui` when their files change, so a deploy reaches a running app |
| `staffing.py` | 200 | how many housekeepers and RQS a day needs |
| `forecast.py` | 230 | reads a multi-day Housekeeping Dashboard export into per-day workload |
| `session.py` | 150 | staying signed in across a refresh |
| `auth.py` | 155 | roles and permissions |
| `roomstatus.py` | 105 | the one vocabulary for a room's state |
| `assignments.py` | 92 | who is on which rooms today (shared by the page and the nav) |
| `account_links.py` | 120 | which staff-sheet row an account is (`account_links` in app_settings): picked on Admin's Create User / Edit User, tried by My Home and My Rooms before any guess from the sign-in -- no Streamlit |
| `pages/13_Whos_Working.py` + `whos_working.py` | 330 | (Hari, 14 Nov) today only: the people working, team by team, with their shift ("HSP 6" for a houseperson route, nothing for a plain ON), and today's RQS 1 / RQS 2. Managers always; an RQS only on a day they are RQS 1 / RQS 2 on the staff sheet -- the menu link appears that day only (`ui._visible("_whos_working")`, cached 5 min). They have the staff workbook for the month, so no other dates on purpose. Not in the Android app (appmode shows three pages). **Roster Import is managers-only** since the same day (`can_manage_users`; it was every admin and RQS) |
| `pages/6_Property.py` | 300 | the property in 3-D, coloured by status — admin and RQS only. Avatars (Hari, 19 Nov): **one per person, at the room they marked last** -- vacuuming, cheering when done, the RQS's thumbs up, waving for help -- with a floating name tag, a "Floor done" bar, and the same in the 2-D plan. **Play** (same day): walk the property as yourself -- corridors and bridges only (`walk`/`where` in the page's script), the team at their doors, rooms needing help or ready for the RQS glowing for XP. Space jumps (twice for a double), Shift sprints, R toggles running, Q/E change floor anywhere in a building, M opens "Go to" (any building and floor, a teammate, the office, the next room), the minimap travels on a click, and "Walk here" on a tapped room starts there. A hunt seeded by the date (same spots for everyone that day): eggs, bunnies -- some on glass shelves that need a jump -- a golden bunny, Pico on a top floor, and ducks in the pools. Carts stand by whoever is cleaning; snow, mountains, a gondola, the lobby fire and the spa's steam are decoration. Play writes nothing; its score is the browser's `localStorage`, per day, and sound is off until asked for |
| `avatars.py` | 400 | the avatars: `place_people` (each person's latest started / cleaned / inspected time across all their rooms, either role, so nobody is drawn twice; `updated_at` only for a room with no times, since the mirror rewrites it in batches; HotSOS times from the future ignored) and the drawing, one 4-frame SVG strip per look and action for the 3-D sprites and the plan's CSS alike -- no Streamlit. A person's look (woman / man / neutral) is `avatar_look` in app_settings, set by a manager on the Property page; **never guessed from a name**, unset is neutral |
| `pages/11_Report.py` | 720 | rooms inspected and cleaned per person, beside their schedule days — managers only; its tables are drawn by `report_table.py` (a static component in `components/report_table/`: click a column name to sort) |
| `report_data.py` | 870 | reads every GC8 Inspections day tab (office PC, 4 PM), matches typed names to people, counts — no Streamlit |
| `report_timing.py` | 230 | the Report's Timing tab: when each room was started, marked done and inspected in HotSOS (the mirror's `room_status`), per housekeeper and per RQS, and the flags for late marking -- no Streamlit |
| `pages/15_Ask.py` + `ask_rag.py` + `ask_log.py` | 1,400 | (Hari, 5 Dec) **Ask**: RAG over the synced GC8 Inspections rows. `ask_rag` indexes the sheet as readable records (one per room per tab, per person per day, weekly and monthly summaries and rankings whose counts are `report_data.tally`'s), retrieves by the question's filters plus BM25, has Claude answer from the records as cited `search_result` blocks, and checks every number and name in the answer is in them. `ask_log` reads the question into filters (rules, or Claude with a structured output) and answers from the counts when there is no key. Managers only; two people fitting a name is a question back. Claude needs `ANTHROPIC_API_KEY` in the secrets and is sent the question and the retrieved records (no guest data: the sync keeps none). `tools/ask_eval/run_eval.py --rag` scores it on a made-up resort's sheet. See `docs/ask-the-log.md` |
| `credentials.py` | 270 | a service password changed on the Admin page reaches every agent PC sealed to that PC's own key; each PC signs in with it before keeping it — no Streamlit |
| `daily_report.py` | 380 | (Hari, 2 Dec) the "Daily Report 📊" chat: the day's charts at 8 AM, how the day ran at 4:15 PM -- see "The Daily Report chat" below. No Streamlit |
| `teams_notes.py` + `arrival_sections.py` | 330 | 7:30 AM: the Arrival Report's notes to the two Teams chats, the housekeeping one with each room's HK and RQS from the sheet; the heading names are shared with the Schedule page |
| `property_map.py` | 400 | where every room is and what it costs to walk between two |
| `daystart.py` | 210 | what to clean first, and when each room is reached |
| `weekend_duties.py` | 170 | the sheet's Carpet and Stripping columns from the staff schedule |
| `clock.py` | 35 | property-local time |
| `floor.py` | 150 | **today's floor, read once for the whole app** -- the one snapshot every page reads (charts with the front desk's marks on them, room statuses, the sheet's unplaced rooms, the mirror's last read), fetched at most every 10 s and fresh after any write. See "How the live data flows" below. No Streamlit |
| `frontdesk.py` + `pages/14_Front_Desk.py` + `frontdesk_board.py` + `frontdesk_view.py` | 900 | (Hari, 21 Nov) the Front Desk page: every room today with HotSOS's status, housekeeper, RQS, started / cleaned / inspected, the current and arriving guest, late checkouts (the Arrival Report's by themselves, the desk's added or changed), and a search that filters as you type. The desk marks a late checkout with the time, guest departed, or a note to housekeeping (`fdmark_<date>_<ROOM>`, one row a room); they reach the housekeeper's card and route at once (`frontdesk.apply` sets `late_checkout`, which daystart reads). The board is a static component (`components/frontdesk_board`): light / dark (remembered on the device; it also dresses the page via `data-fd-theme`), count-up tiles, a glow on a room whose status just moved, toasts that wait for the page's ack of each save. The `frontdesk` role sees this page only (`auth.HOME`, `ui._visible`, the topnav guard); managers (admin) have it too |
| `appmode.py` | 130 | the Android app's view (BGVSchedulingApp, a WebView, recognised by its user agent or `?app=1`): no menu, phone margins, only My Home / My Rooms / Profile -- other pages say they are on the website; hidden page links the app's bottom tabs click; language + sign out on Profile. Browsers see no change |

### Inside `cleaning_scheduler.py`

| line | section |
|---|---|
| 43 | CONSTANTS — `SVC_*`, `MAX_FC` 380, `LOW_MIN` 330, `NEED_HK_PREFIX` |
| 160 | CSS |
| 915 | SESSION STATE — `_init_state`, `_auto_apply_today`, `_save_reassignment`, undo |
| 1212 | LOGIN GATE |
| 1684 | GROUPING LOGIC — rooms into charts |
| 2845 | STAFF ASSIGNMENT — charts to housekeepers and inspectors |
| 3222 | HTML BUILDERS — the chart cards |
| 3486 | SIDEBAR — attendance, RQS roles, daily-service team |
| 3854 | MAIN INPUT · 3999 SNAPSHOT · 4028 GENERATE |
| 4223 | RESULTS, then the three tabs: `tab_sched`, `tab_reassign`, `tab_fd` (the Front Desk board, since 26 Nov) |

## The data

**A chart** (`groups_data`): `label`, `service_type`, `housekeeper`, `inspector`,
`rooms`, `time`, `blds`, `floors`, `c140`, `c120`, plus flags `dv_rqs2` (the Dust n
Vac round, RQS 2's, never wants a housekeeper) and `verify_group` (stayovers, P/U
models, no-guest rooms — deliberately unassigned).

**A room**: `room`, `guest`, `arriving`, `res_type`, `status` (In House / Pending),
`service`, `time`, `bld`, `floor`, `pet`, `late_checkout`, `notes`, `verify`.

**Supabase tables**: `schedule_full` (today's charts, keyed by DATE), `room_status`
(one row per room per day), `app_users`, `login_events`, `schedule_log`, and
`app_settings` — a TEXT key plus JSONB payload used for everything that has no table
of its own: `roster`, `staffsched_*`, `lang_<user>`, `session_<hash>`,
`noteseen_<user>`; for the Report, `report_sync`, `report_days_<YYYY-MM>`,
`report_names` (its name fixes) and `staff_left` (people who no longer work here). `account_links` is each account's row on the staff sheet, set on the Admin page. (`mq_<username>` rows are the answers from the managers' questionnaire, a page removed on 14 Nov; nothing reads them.)

`room_status` columns, and there are no others: `date, room, status, group_label,
housekeeper, inspector, started_at, cleaned_at, inspected_at, marked_clean_at, notes,
swapped_from, updated_by, updated_at`.

**Room states** live in `roomstatus.py`: `pending → cleaning_started → cleaning_done
→ inspected`, with `already_clean`, `dnd` and `help` off to the side. `NEXT` is the
road, `RQS_ONLY` is the sign-off, `META` is the label and colours. Change a colour or
a label there and both the phone page and the Live board follow.

## How the live data flows -- one writer each, one reader (Hari, 21 Nov)

"Use one process where it puts the data and from there deliver to all the
tabs." Each kind of data has exactly one writer, and every page reads today
through `floor.today()`:

| data | the one writer | when |
|---|---|---|
| `schedule_full` (the plan) | the 5 AM build / a Generate; then **only the office PC** keeps it in line -- `app_sync.from_hotsos` after every mirror pass (rooms follow their HotSOS holder), `app_sync.from_sheet` every 10 min (RQS edits, rooms added on the tab) | build, then every 2 / 10 min |
| `room_status` | the office PC's HotSOS mirror (`sync_room_status`); the floor's taps only on a day HotSOS is down (`roomstatus.mirrored()` off) | every 2 min |
| `fdmark_<date>_<ROOM>` | the Front Desk page (`frontdesk.py`) | when the desk marks |
| `sheet_unplaced` | the office PC's sheet pass: rooms on today's tab with no housekeeper yet | every 10 min, on change |
| `hotsos_status_sync` | the mirror: when it last read HotSOS | every 2 min |

**One reader.** `floor.today()` holds one snapshot per server process -- the
saved charts with the desk's marks laid over them (`frontdesk.apply`), the
statuses, the marks, the unplaced rooms and the sync record -- and refetches at
most every `REFRESH_SECONDS` (10). `db._touches_floor` marks it stale after any
write to those tables, so whoever wrote sees it on their next draw; the office
PC's writes arrive within 10 s. Measured: the first read 6 queries, then 50
page reads 0. Before this every page joined the tables itself on its own timer
(My Rooms 5 s, Dashboard and Property 20 s, the desk 8 s, the Schedule page's
Live tab on each load). `assignments.todays_charts`, the Dashboard, Property,
Stats, the Schedule page's Live tab and hand-held view, and the Front Desk all
read it now. It hands out the shared object: `floor.copies()` (and
`todays_charts`) for anything that edits what it got.

**Rooms follow HotSOS in one place.** `assignments._rehome` used to move rooms
to their HotSOS holder at read time, by a looser rule than the office PC's (a
moved room joined *any* chart of its new holder, the Dust n Vac round
included), and the Dashboard didn't do it at all -- so tabs could name
different housekeepers for one room. It is gone; `reconcile_charts` is the
only place. What `_rehome` also covered -- a day no push got through (20 Nov:
the 5:30 push failed on a changed HotSOS password and the team handed rooms out
in HotSOS by hand) -- the office PC now covers: no push today, the 5 AM
build's plan untouched (`generated_by` "auto-5am") and HotSOS holding at least
`HAND_TRUTH_MIN` (5) of today's rooms (`held`, counted by the mirror) and
HotSOS becomes the truth for the day, logged and recorded in
`hotsos_truth_since`.

**After a deploy:** Streamlit Cloud does not restart the process on a push,
and `floor`, `assignments`, `db` and `auth` are imported modules (fresh.py
reloads only what a page asks for). A change to them goes out with a
requirements.txt touch, which does restart it; the office PC agent picks up
its side (`reconcile_charts`, `sync_sheet`) on its next start.

**The desk's Pre-Reg list** (prereg.py, Hari 25 Nov). The "Pre-Reg" tab of
"Daily Tasks Ops Departments.xlsx" (GC8Team; no OneDrive copy on the office
PC) is read through SharePoint by file id (`sharepoint.fetch_by_id`) every 5
minutes in the mirror's hours (`hotsos_agent.sync_prereg`) into app_settings
`prereg`; floor.py carries it, and the board's Pre-reg tile counts the rooms
on it not inspected yet. The tab combines lock-offs ("3246EGHI" = E, G, H, I;
a bare number = every room of it today) -- `prereg.split`. The guest's name
and phone numbers are never copied. The tab has no date: a list identical to
an earlier day's is `carried` and not counted. A failed read keeps the last
list and records `error`.

**The Schedule page's third tab is the Front Desk board** (Hari, 26 Nov:
the Live tab "is redundant, front desk view gives a much better approach").
`frontdesk_view.show(key)` is the whole board -- the save, the staleness
check, the 30 s fragment -- drawn by the Front Desk page (`fdb`) and the
Schedule tab (`fdb_sched`); marks save only for can_view_frontdesk (desk,
managers), an RQS sees it read-only. The Live tab's grid and its bulk status
panel are gone, and so is **the Dashboard page** (pages/1_Dashboard.py, same
day: "not needed"); `can_view_dashboard` still gates Forecast.

**Handing the PCs to another account** (Hari, 25 Nov). Admin → Service
Passwords → Microsoft 365 takes an e-mail and password (a manager's, if the
account in use is switched off), sealed per PC like HotSOS. The PC signs a
*new* profile (`~/.bgv-agent/pa-browser-<email>`) in with them
(m365_login.py: Microsoft's page, then GPLRINC's ADFS at fs.grandtimber.com,
then a phone approval whose number is shown on the Admin page), checks it
reads GC8 Inspections, the Daily Tasks workbook and Outlook, and only then
switches (`agent.json` m365_user / m365_profile; sharepoint.PROFILE). The
password stays in that PC's Credential Manager ("BGV M365") so the agent can
sign in again when the session lapses (from sync_prereg's signed-out error,
at most every 2 hours). After a hand-over the CDP window (the original
profile) is never used. What the app can't take over is listed under "Not
set here": the PC's Windows sign-in and OneDrive, the Power Automate flows,
the Office Script, and the e-mails that go to one mailbox. **Those are
scripted in `tools/handover/`, run in the order of
`docs/account-handover.md`** (Hari, 2 Dec, the hvardan -> hariu switch):
`setup_pc.ps1` (installs, venv, the ortools DLLs, secrets, Startup
shortcut), `step1_connections.py`, `step2_office_script.py`,
`step3_flows.py` (all seven flows through the Flow API, the Teams addresses
stored for the app), `ssrs_subscription.ps1`.

**The Teams chats' addresses are set on the Admin page** (Hari, 25 Nov).
Admin → Service Passwords → Teams chats: each chat's workflow, its address
(shown cut short -- it works like a password), the last morning send, a
"Send test card" button, a box for a new address (`teams_notes.set_webhook`,
checked by `valid_url`; the replaced one kept in `history`, three deep, for
"Undo last change"), and the steps to make the workflow again from the
"Send webhook alerts to a chat" template under a new account
(`teams_notes.RECREATE`). The cards are built by the app, so the workflow
itself holds nothing to back up.

**A role the database doesn't take yet** (`db.NEW_ROLES`). `app_users` has a
CHECK on role (supabase_setup.sql), and the publishable key can't ALTER it.
Until the ALTER for `frontdesk` is run in Supabase's SQL editor, such an
account is stored as a housekeeper -- the least it could do if anything went
wrong -- and its real role is in app_settings `account_roles`
{username: role}, which only `db.get_user` / `load_users` read (every
sign-in, session restore and the Admin page go through them).
`create_user` / `update_role` store the real role once the database takes it,
and drop the entry.

## The building

`property_map.py` holds the property's shape, taken off the floor plans posted by
the service elevators and checked against all 245 rooms that have ever appeared on
a chart. Three things in the room code are not what they look like:

- **The level digit is not the level.** Digit 0 is *two* levels — Plaza and Terrace —
  split by room number, in buildings 1 and 3.
- **Building 1 has no rooms on level 1** (lobby, pool, spa) and **building 2 has none
  on Plaza or Terrace** (parking, and the housekeeping office).
- **Building 3 renumbers the same plate on its low levels.** 3240A, 3020A and 3010A
  are the same door on three levels. `_canon` undoes it so one floor plan serves the
  whole stack.

Buildings 2 and 3 **do not touch**. Building 1 is the link: bridges to 2 at Plaza,
Terrace, 1 and 2; to 3 at Plaza and 1 only. A chart holding rooms in both 2 and 3
costs two bridge crossings, and that is the single most expensive thing a chart can
do — about eight minutes a round trip.

`property_map.py` also carries what is *not* a guest room — service lifts, trash
chutes, laundry and ice rooms, refill closets, stairs, the housekeeping office
in building 2's Terrace, and the amenity volumes on the three levels that hold
no rooms at all. That is not decoration: a housekeeper's day is largely trips
between a room, the linen, the refill closet and the chute, and it is the
groundwork for costing those trips rather than only room-to-room ones.

`travel_seconds(a, b)`, `best_order(rooms)`, `chart_travel(rooms)`, `spread(rooms)`.
The seconds are estimates with names (`ELEVATOR_WAIT`, `BRIDGE_CROSS`…) so they can
be tuned once somebody times a real trip; what matters is their ratio. Rooms are
ordered by route on the chart card and on the phone page — the order a housekeeper
reads down her list is the order that walks least.

## Daily Service charts

`split_daily_service` packs **each building on its own first**, so every chart a
building can fill by itself is single-building by construction. Only each
building's trailing part-chart is left over, and each of those keeps a chart to
itself until the headcount forces a merge — cheapest merge first, scored in
bridge crossings from `pmap.BRIDGES`.

It used to sort every room by building and cut wherever the cap fell, then run a
tightening pass that pulled the first room of a later chart forward. Between them
**half the DS charts touched more than one building**, and housekeepers
complained about being sent across the property. Two rules keep it from coming
back: **never merge a remainder that the budget does not force**, and **never
merge on size alone** — packing by size pairs buildings 2 and 3, the only two
that do not touch, which is the single most expensive chart the property can
produce.

The arithmetic is why it is free: full charts plus packed remainders needs
exactly `ceil(total/cap)` people. Measured over every stored day — same 216
housekeepers, single-building charts 112 → 153, rooms stranded away from their
building 18% → 11%.

Not fixable in code: **`DS_CAP` is 460 minutes against a 330-minute day.** The
median DS chart is exactly 460 and 87% are over 330. Either those minutes are
nominal and badly beaten, or DS is structurally overloaded — a staffing
question, and not one the packer should paper over.

**A Daily Service round is filled to the cap before anyone comes off Full
Clean for it** (HP's rule, 15 October). `balance_light_charts` used to move
rooms off any round over `LOW_MIN` to whoever was light, which on 15 October
cut Lilliam's round to 330 and handed 125 minutes to Luis Urbina on Full Clean:
three people on 770 minutes two cover. It now only hands *open* charts to the
light. Don't reintroduce sharing a staffed round.
An open chart goes to the light first, but to anyone whose day stays within
MAX_FC if nobody light can take it (24 Oct: a 20-minute room stayed open
beside Josselin at 330).

**Daily Service is filled one housekeeper at a time** (`_ds_fill`, HP 21
Oct: "only pick the next housekeeper if the previous one is filled with 460
or near"). Cutting a walk wherever the cap fell left each round 5-25 minutes
short, and on 21 October those shortfalls made a sixth person with 55
minutes. `_ds_fill` asks CP-SAT for exactly ceil(total/cap) rounds, every one
but the last as full as the rooms allow, then the fewest buildings and levels
(weights `DS_W_*`; filling outranks walking). Over the 40 stored days to 21
October it never needs a person more than the old packer and saves one on
21 October; a few rounds touch a building more, and the last round is often
small -- that person is then free for other work. Big days take 10-20 s. No
solver, or no answer in time: the old building-first packing below.

**A Daily Service round the team can't cover goes to whoever is free**
(Hari, 26 Nov). The team is reserved for Daily Service, and a round beyond it
got "Need Housekeeper N" for good: the 27 Nov preview had DS-D (220 min) open
while Maricruz Peralta, ON, had no rooms -- `balance_light_charts` only deals
to people already holding a chart. `assign_hk_building_aware` now offers such
a round to the general pool *after* every Full Clean chart is staffed, so
nobody comes off Full Clean for it (HP's rule above still holds).

**Spare Daily Service time takes open Full Clean rooms** (`ds_take_open`).
A Daily Service housekeeper under the cap takes the nearest open apartments
whole, onto a Full Clean chart of their own (a chart never mixes services),
within fcpack's rules and the Daily Service cap for their day.

**Somebody down for Daily Service whom the rounds don't need does Full
Clean** (HP, 21 Oct). The Daily Service team is held apart so only Daily
Service charts draw from it, and each round is filled to the cap before the
next starts. On 22 October 340 minutes made one round, for Adrian, and
Amalia -- also down for Daily Service -- sat free beside 560 minutes of Full
Clean with nobody on it. `assign_hk_building_aware` now hands whoever is
left of the team back to the general pool once every round has its person.

**Weekends: carpets and stripping** (`weekend_duties.py`). The schedule names
them: "CARPETS/BLD 3" (earlier "Cleaning carpets BLD 3") does that building's
**pet** Full Cleans only -- Pet = X -- two on one building split it by area;
"Stripping linen" strips the Full Cleans of every building with 25 or more
(Saturday buildings 1 and 2, Sunday building 3, on every weekend Aug 15 - Oct
11), one building each or a building split between two. The 5 AM build and the
Schedule page's download both fill the sheet's Carpet and Stripping columns.

**The housepersons mark their own carpet and stripping rooms** (`duties.py`,
HP 16 October). The 5 AM build keeps the same Carpet / Stripping assignment as
`duties_<date>` (published days only, never a preview). A houseperson -- a
`houseperson`-role account (HP 21 Oct; housekeeper-role until then), e.g.
`josez`, display name "Jose Zendejas", with a housekeeper's permissions and
`auth.is_housekeeper()` true -- opens My Rooms and sees only those rooms, each Not started / Done, with
Reset to take a tap back; each person's marks are their own row,
`dutydone_<date>_<username>`. RQS and managers get a read-only list under the
My Rooms header. A houseperson with nothing that day is told so instead of
being handed the housekeepers' name picker. None of it touches `room_status`,
HotSOS or the inspections. An RQS who later retypes a name in the sheet's
Carpet or Stripping column does not reach the app: the 5 AM assignment stands.

## Full Clean charts, and who inspects them

**One packer, `fcpack.pack`.** There used to be two, chosen on the Schedule
page (`fc_mode`): "stay in one building" and "fewest housekeepers". That choice
is gone, and so is the `fc_mode` widget — `db.save_fc_mode`/`load_fc_mode`
survive unused.

It was never a real choice. Both answers broke the same two rules, and neither
broke them in a way the other fixed. On the 12 September sheet:

| | one building | fewest HK | `fcpack.pack` |
|---|---|---|---|
| charts (floor 27) | 30 | 29 | **29** |
| guest apartments split | **11** | **8** | 0 |
| 140/120 rule broken | 0 | **1** | 0 |
| cross-building | 0 | 3 | 0 |
| mean floor span | 0.20 | 0.76 | 0.28 |

**The rules live in `fcpack` now, at the top of the module, and every pass goes
through `_legal`.** A chart may not split an apartment, run over the cap, hold
more than one 140 or a 140 beside more than one 120, or hold rooms in both
building 2 and building 3.

**The 140/120 rule is `_fc_feasible`'s, and it always was.** The scheduler has
stated it since the solver was written. The bug was that `_tidy_full_clean`
flattened the solver's legal charts back to a list of rooms and handed them to
a packer that knew neither that rule nor what an apartment was. `140+120+120`
comes to exactly 380 and passes a minutes check, which is why a minutes check
was never enough.

**An apartment is guest + room number + floor**, the same test
`_cluster_adjacent_same_guest` uses. A guest holding 2336E, 2336G and 2336H
holds one lock-off apartment with doors between the rooms; two housekeepers in
it is two people doing one turnover. A guest holding rooms in two *buildings*
is two bundles — that split is real, and the floor is fine with it.

**A bundle that cannot legally be a chart is split, not forced.** Two 140s
behind one door, or more than 380 minutes, has to go to two people whatever
anybody prefers. Without `_split_illegal` the bundle would be forced whole onto
a fresh chart and quietly break the cap — the fault this module exists to stop.

**Still only measured on one day.** The old two-mode numbers came from 67
stored days; these come from the 12 September sheet alone, because the machine
this was written on has no database credentials. Re-run the comparison over the
stored days before trusting the headcount figure.

**Floors per chart is the wrong measure; the span between them is the right
one.** Counting floors treats Plaza-and-4 the same as 2-and-3, and to somebody
pushing a cart one is a lift ride past three landings and the other is a
staircase. Over 61 stored days, packing by floor moved the mean span from 1.01
to 0.64 for about a third of a housekeeper a day.

**Slack-gathering is part of the same search.** `balance_low` is gone; its job
is the third term of `fcpack._score`, which ranks an arrangement by *(fewest
housekeepers, least walking, fewest short days)* and descends on it with three
moves — shift one bundle, swap two, empty the lightest chart outright. The
third is what removes a housekeeper; the first two make room for it. Every move
goes through `_legal`, so none of them can smuggle a broken rule back in.

Count comes first because a housekeeper is a whole shift and a crossing is a
few minutes. Travel outranks fullness because a short chart is somebody's easy
day and a long walk is nobody's.

`_tidy_full_clean` **audits the redeal and can refuse it**: a lost room, a
broken rule or an extra housekeeper and the solver's own charts are handed back
untouched. That guard is what makes the redeal safe rather than merely better —
`solve_full_clean` already produces legal charts, so falling back always lands
somewhere legal.

`solve_full_clean` picks the fewest housekeepers and the tidiest arrangement it
can find at that number, but it packs the whole property as one pool, so a chart
boundary lands mid-building and the chart spills over. `_tidy_full_clean` redeals
the result through `fcpack.pack`, which seeds one building at a time down the
floors in order and then descends on *(count, travel, short days)*. **It can only
be free**: more charts than the solver used, or any rule broken, and it hands the
solver's answer back untouched.

Building 1's minutes, building 2's and building 3's each round up to a whole
person on their own, and on many days that still comes to the same total, which
is why building purity is usually free. On 12 September it was entirely free —
29 charts, the same as the pooled answer, with nobody crossing at all.

**The last word on each building is `fcsolve.pack`, an exact solver.** The
passes above are local search -- one apartment moved or swapped at a time --
and they stop where no single move helps. Lifting a short group usually needs
a chain (A gives to B, B gives to C), which no pairwise trade can see; the 19
September commit said so in as many words, counting 138 forced short groups
against 170 shipped. `fcsolve` states the same hard rules to OR-Tools CP-SAT and
solves in three steps, each holding the one before fixed: **fewest groups**,
then **fewest under `LOW_MIN`**, then **nearest together** -- level span,
floors touched, corridor walked, a short group topped up from nearby rooms.
Its weights are named at the top of the module.

`_fc_exact` is the guard, in the same spirit as `_tidy_full_clean`: the
heuristic's groups go in as the solver's starting point and come back
untouched if ortools is missing, nothing is found in time, a room is lost, a
rule is broken *beyond what the heuristic already had* (an apartment over 380
is split on purpose, and `audit` counts that split on both sides), or the
answer has more groups -- or as many with more people short. So it can only be
free. The three buildings solve in parallel threads; CP-SAT releases the GIL,
and the deterministic time limit keeps the same sheet giving the same groups.

Measured on 30 sample days drawn from the room plan (no database on the
machine it was written on -- re-run `bench.py` over the stored days): see the
commit for the table. **Banning 120+70+70+70 outright is free at the optimum**
-- the solver proved it on all 30 days. The ten housekeeper-days it cost in
`381d35d` were the heuristic's, not the rule's. It was a soft price in step 3
for a while, cheaper than one level of walking, and the solver paid it to save
a staircase: seven 120+70+70+70 charts on 4 October. **It is a hard rule now,
in `fcpack._legal`**, so every pass refuses it. The one exception is a single
apartment of that shape, which cannot be split.

**Building 1 is packed with its neighbours too** (`pack_fc_sequential`,
HP 23 Oct: "pack tight"). Each building packed alone left every building's
last, part-filled group as a person of its own: 23 October was five people on
1,320 minutes that four carry, because building 2's 190 and building 1's 260
could not meet. The day is now also packed as building 1 + 2 beside 3,
building 1 + 3 beside 2, and the whole day as one region (`fcsolve` forbids
buildings 2 and 3 on one chart and numbers levels per building, so crossing a
bridge costs walking in step 3); the layout with the fewest groups, then the
fewest short, then the fewest crossing wins, and a merged layout is solved
only when its lower bound could beat what the separate one actually came to
(its own lower bound hid 24 October's 17 against 18). Replayed over the 60
stored days to 23 October: weekdays 495 -> 459 housekeepers and 113 -> 50
short charts, weekends 435 -> 422 and 35 -> 15, never worse on any day; the
price is 1-3 charts a day crossing a bridge (8 on 5 September, which saved
two people). 8 s a light day, 23 s a heavy one (46 s at most).

**Short of people, the short charts are filled from the unstaffed ones.** The
packer plans one housekeeper per chart, so on a short-staffed day the last
charts go to "No HK available" while a short chart still goes home early -- 4
October had Josseling on 120 and Nury on 210 beside 1,410 unstaffed minutes.
`fill_from_unstaffed` runs after housekeepers are assigned: lightest person
first, it tops each staffed chart as close to 380 as the rules allow from the
nearest unstaffed apartments (never between buildings 2 and 3 for that
person's home building), trades apartments with `_fc_tighten` to win the
floors back, and re-packs what is left so the unstaffed charts count the
people still needed.

**Somebody borrowed who turns out not to be needed goes back to their duty**
(`release_borrowed`, HP's call on 16 October). Borrowing counts how many are
missing from the first staffing and then staffs the day again from the top,
which hands each borrowed person a chart of their own however small -- that
morning Luis Urbina came off touch-ups for one 70-minute room while Maricruz
stood at 260. Each borrowed housekeeper, lightest first, is now tried without:
their charts go back to unstaffed and `fill_from_unstaffed` /
`balance_light_charts` deal them out under the same rules. Nothing more left
unstaffed than before means they stay off rooms (`released` in the session and
the build's record); otherwise the day is kept exactly as it was.

**Light duty: free if the day allows, else the lightest day** (HP, 4 Nov).
Admin → Light Duty keeps a list of names (`light_duty` in app_settings; the
reason is never stored). `ease_light_duty` runs last in `_staff`: a free
scheduled housekeeper takes their whole day if the building 2/3 rule allows;
otherwise their rooms are shared out by the usual short-day passes if that
leaves nothing more unstaffed; otherwise they swap days with whoever has the
lightest one they could legally trade. The 5 AM build's record says which,
under `light_duty`.

**And a scheduled housekeeper with no chart goes on first.** Re-staffing
with the borrowed people in can leave somebody on the schedule over: on 24
October Lilliam Peralta (ON) had nothing while Luis Urbina and Araceli Duarte
were pulled off Dust and Vac and shadowing, and the passes only deal rooms to
people already on a chart. `release_borrowed` now first hands a borrowed
person's whole chart to a free scheduled housekeeper who may legally take it
(the building 2/3 rule), and the borrowed person goes back to their duty.

**Breck Inn is another property, never a duty to borrow from** (HP, 4 Nov).
Adrian's "Breck Inn" days were read as an ordinary other duty, and on a short
morning `borrowable` pulled him onto 4 rooms while he was working there.
`_NEVER_BORROW` lists it now, beside HSP, sick and VTO.

**Fair share: rooms first to whoever has had the fewest** (Hari, 25 Nov).
Charts went out in the staff sheet's order -- each chart took the next person
in its building's pool, each RQS round the next inspector -- so whoever sat at
the bottom was left free whenever there were more people than work, the same
people day after day (four weeks to 24 Nov: Miguel Castor on 21 days,
inspecting on 5; Mayra, Grace, Alejandro, Sayra free 10-11 of 18-19).
`fairness.py` now orders both lists before `_staff`: the fewest **rooms per
day on the schedule over the year** first (Hari, 25 Nov: "the whole year, to
be fair"; cleaned for a housekeeper, inspected for an RQS -- `report_data`'s
own counts, so the Report and the build can't disagree), as **work per day
they had rooms** -- the Rooms view's "rooms per day", every day the same
(`rate`, `_weighted_rate`; Hari 25 Nov: "just use this value", his 1,282 ÷
121 = 10.6). Days on with no rooms don't lower it; they break ties. Work is points for a housekeeper -- a Full Clean (or deep
clean) room 3, a Daily Service 1, Dust n Vac not counted (`HK_POINTS`, Hari
25 Nov) -- and Full Clean inspections for an RQS. Then the larger share of
days left free; then fewer rooms;
level people keep the sheet's order. Per day, not a total: a total over a
year favours a new hire or someone back from leave for months. Days **free to work** (`free_to_work`: on for ordinary work, not
other-work/project, for an RQS not RQS 1 / RQS 2) are counted for the tie
and the card's "more days on with none". `assign_hk_building_aware` hands out the biggest chart first
within each service and building (buildings keep their incoming order, so who
borrows across a bridge is unchanged), Daily Service the biggest round first,
and `assign_inspectors` gives the biggest round to the first inspector (which
charts make a round is unchanged; small rounds come last, where the RQS 2
rule takes them). RQS 1 and RQS 2 keep their roles; light duty still frees
its person first. Every Generate and 5 AM build records the order it used with
each person's numbers (`fair_share` in app_settings, 21 days kept; previews
write nothing); the Report page's **⚖️ Fair share** view shows it beside what
each person got. Off switch: `fair_share_on` {"on": false}. Dry run of
26 Nov: Minoska (46 rooms) on a chart where the sheet order left her free,
Lilliam (65) free instead; Mayra (70) the 11-room round, Hari (112) the 3.

Inspectors are batched the same way: a building at a time, its trailing
part-batch left alone until there are not enough inspectors, then merged
cheapest-bridge-first. RQS rounds crossing a building 245 → 192.

Charts are handed to inspectors in **walking order** — `_chart_place`, which
reads building, level and corridor position off `property_map`. Two things it
fixes: `_primary_bld` sorted buildings 1, 2, 3, which puts 3 next to 2, the
only pair that does not touch; and the old key sorted on `g["floors"]`, the
second digit of the room code, which is not a floor (0 is Plaza *and* Terrace,
and building 3 renumbers its lower levels). `_insp_travel_score` had the same
two faults and now scores real levels and real bridge counts — crossings 130 →
112 over 67 days.

The one round a day that covers all three buildings is the Daily Service and
Dust n Vac inspector, which is property-wide by design. It is not a Full Clean
problem and no amount of sorting will change it.

## The day## The day

`daystart.py` decides what to clean first. The order is not a sort — it is a
simulation of the day from ten in the morning, choosing at each step the room
that costs least to reach *and* is worth doing next, where **waiting for a guest
to leave counts as cost**. That one idea is what pushes late checkouts to the
back without a rule saying so, and it is why the module is a loop rather than a
`sorted(key=...)`.

HP's clock: **carts roll at 10:00, the floor should be done by 15:30, guests
check in at 16:00.**

**The 70/120/140 on a chart are standards, not durations.** HP says the floor
beats them, and the numbers agree: Full Clean charts run a median of 350 minutes
against a 330-minute window. So `plan_day` paces — it takes whatever is left of
the window once walking and waiting are removed and spreads it across the rooms
in proportion to their sheet minutes, giving each room a **done-by** time. That
is what the card shows, because "be finished here by 11:45" survives the day
slipping and "start at 10:07" does not.

Pacing runs *after* ordering and iterates, because the two depend on each other:
compress the morning and a late-checkout room gets reached before the guest has
gone, which changes the waiting, which changes the pace. It never exceeds 1.0 —
a light chart finishes early, and stretching rooms to fill the day would be a
fiction — and never drops below `MIN_PACE`, below which the chart genuinely does
not fit and is left visibly overrunning instead. Measured over every stored day:
**95% of charts land on 15:30, median pace 0.92**; the 5% that cannot fit at
`MIN_PACE` overrun on screen where somebody can see them.

**Big rooms first**, HP's rule, is `SIZE_SECONDS` — and it is 1.0 because the
effect saturates there. Measured over all 1,387 charts it lands the 140s a third
of the way through the day, the 120s at the half and the 70s at three quarters;
2.0, 3.0 and 5.0 give that same order while walking 2%, 4% and 8% further. It
sits well under an early check-in's 600, so a promise made at the front desk
still outranks a big room, and a late checkout still overrides both because
waiting is priced.

Signals actually in the data (checked, not assumed): `late_checkout` carries real
times ("Late Out: 10:30 am"), `notes` carry **"early in"** and "vip", `arriving`
holds the incoming guest's name — not a time, so there is no per-room deadline,
only "somebody is checking in here today". Dust n Vac rooms carry **no minutes at
all**; `UNTIMED_MINUTES` is a stated guess and `summary()["untimed"]` counts the
rooms it was applied to so the page can say the finish time is an estimate.

**The morning's sheet goes to HotSOS by itself, every day** (Hari, 15 October:
"if they want changes they can manually do it later"). `hotsos_auto_push` in
app_settings holds `{"daily": true}`; `hotsos_agent.auto_push_due` queues one
Push after 05:30 once the 5 AM build is done, skips it if somebody pushed
first, and gives up at 9 AM. Its `days` list also carries a year of dates so
an agent still running code from before the `daily` flag pushes too. Room
changes after that are made by hand, in the app or in HotSOS.

**The app's charts follow HotSOS, but a room never changes service by
moving** (`app_sync`, 17 October). Every two minutes the mirror reads who holds
each room in HotSOS and moves the room to a chart of that person's. It used
to fall back to *any* chart of theirs: HotSOS gave 1423A and 1524F, Full Cleans
of 120 and 70, to David Serrano, whose only chart was RQS 2's Dust n Vac round,
and the app showed them as Dust n Vac all day. A room now joins a chart of its
own kind or gets a new one, and a non-Dust n Vac room found in the round is
taken back out.

**The sheet's later edits reach the app** (`app_sync.from_sheet`, HP 22
Oct). After the push the team keeps working in GC8 Inspections: on 22 October
the RQS changed on 18 rooms after 8 and 7 rooms were typed in by hand, and
the app -- phones, Live board, the Report's Timing tab -- kept the 5 AM
picture. Every ten minutes after the push, on the mirror's thread (so it and
the HotSOS reconcile never write the charts at once), the office PC reads the
day's tab from the synced copy when it has changed and carries over the RQS
on each room (a chart whose rooms now name two RQS is split, one chart per
RQS) and rooms added under a housekeeper `staff_names.resolve` recognises.
Who cleans a room still follows HotSOS. The Timing tab takes the RQS the 4
PM Report sync read off the sheet for every synced day.

**A housekeeper typed on the sheet after the push goes to HotSOS**
(`hotsos_agent.follow_sheet`, HP 5 Nov). A Dust n Vac room found dirty got a
housekeeper on the sheet, and HotSOS kept it on the round until somebody moved
it by hand. On each sheet pass, a HSKP cell that *changed* since the last pass
is sent to HotSOS (the 5:30 push's own name match and AssignRoom call), so a
room moved by hand in HotSOS is never pulled back to an older sheet name. Not
sent, and logged: an unmatched name, a room already cleaned or inspected in
HotSOS, more than 12 cells at once (a pasted tab -- press Push). A blanked
cell unassigns nothing. HotSOS's task (Departure Clean / Dust & Vac / No Task)
is its own and does not change with the person. Record: `sheet_follow`
(today's cells, moves, skipped); off switch: `sheet_follow_hotsos` {"on": false}.

**An RQS's Inspected in My Rooms reaches HotSOS even when nobody marked
the room cleaned** (Hari, 26 Nov). HotSOS refuses Awaiting Service ->
Inspected (HTTP 207, the room listed failed), so 1424F, 1424E and 1223C were
retried for hours while the mirror kept putting them back to pending.
`hotsos_agent._clean_first` now marks such a room Cleaning Started, then
Occupied Cleaned (stay-over) or Vacant Cleaned, then inspects it; each step
is logged in the queue's `log`. Status ids from HotSOS's own
`_assignmentStatusMap`: started 5, inspected 9, vacant cleaned 11, occupied
cleaned 12 (`hotsos_client.set_status`). The Timing tab will show such rooms
as "marked together"; that is expected.

**A second PC stands in when the office PC is off.** `hotsos_agent.py backup`
(Task Scheduler "BGV HotSOS Backup" on Hari's PC, `run_backup_agent.bat`)
answers Preview and Push only while the office heartbeat is over three minutes
old, writes the heartbeat under its own name while it does, and goes quiet on
the office PC's first beat back. It never builds, forecasts or imports: SSRS is
office-network only. HotSOS and SharePoint both answer from outside, so the
backup needs only the HotSOS login and a Microsoft 365 sign-in in its own
`~/.bgv-agent/pa-browser` profile (`signin_sharepoint.bat`). A press is run by
one PC at most: the backup skips any request whose id is already in the result.
The office PC beats from a thread of its own (`start_beat`), as long as its
loop came round in the last 15 minutes: when the loop wrote the beat, the 5 AM
build -- three or four minutes of nothing else -- read as an outage and the
backup stood in (19 and 20 Oct).

**GitHub watches the office PC from outside** (19 Nov). The PC sends its own
alerts, so it can't say it has gone quiet: on 12 Nov a Windows Update reboot
at 00:34 stopped everything until a sign-in at 08:45, unnoticed. The
`Watchdog` workflow (`.github/watchdog.py`, every 30 min at :07 and :37)
reads the database and posts to the `test` Teams webhook when the heartbeat
is over 20 minutes old or the backup PC is writing it, when today's build
isn't done by 5:45 (or failed, or is stuck "running"), or when the app misses
two health checks running. Once per problem, again after 6 hours, and a line
when it clears; record `gh_watchdog`. Secrets `SUPABASE_URL`/`SUPABASE_KEY`
(the app's publishable key). **The repo is public, so are the run logs**: it
prints counts only. "Run workflow" with *test* ticked posts a test card. The
`Tests` workflow runs `tests/` on every push to main (no secrets needed).
Why the tasks still start only at sign-in: the agent reads and writes the
OneDrive-synced folders, and OneDrive syncs only in a signed-in session; and
hvardan isn't a local admin on the domain PC, so auto-logon or Windows Update
restart hours are IT's to set.

**A skipped big-workbook tab is retried, and call-offs after the build are
flagged** (3 Nov). The 5 AM build asks SharePoint once before writing GC8
Inspections 2026; that morning it answered 503, the tab was "skipped", nothing
tried again and the alarm only knew "error" -- the RQS had no Nov 3 tab and
every sheet -> app pass failed. `retry_big_tab` now runs before each watchdog
pass and copies the daily workbook's tab across (`daily_build.copy_big_tab`,
under write_big_tab's rules: never over a tab the team made or edited), and a
skip that lasts 30 minutes alerts. The same morning two housekeepers were
marked no-call at 07:24, after the push, and their two 460-minute rounds sat on
them: `agent_watch.called_off_with_charts` alerts when somebody the staff
schedule has off still holds a chart. It never rebuilds or pushes by itself --
after the push the rooms are in HotSOS, and reshuffling them is a person's call.

**Service passwords are changed on the Admin page, not at each PC.** Each agent
publishes a P-256 public key (`agent_pubkey_<host>`) and keeps the private key in
Credential Manager; the page seals the new password to every PC's key, and the
PC signs in with it *before* saving it, so a typo can't lock it out. Microsoft
365 is a browser sign-in, not a stored password: the page can only Test it or
open the sign-in window on that PC. A PC that has not run this code yet has no
key, and the page cannot reach it.

**At 7:30 the Arrival Report goes to Teams, cut two ways.** "GC8 AM Houseperson
7am -3pm" gets room moves, cribs, highchairs, rollaways, special requests and
dogs -- room numbers only, they know where the rooms are (Hari, 15 October).
"GC8 - Housekeeping" gets VIPs, moves, stayovers, robes, celebrations, early
ins, late arrivals and late checkouts, each room with its HK and RQS from the
day's tab, read live. Each chat has a Power Automate flow from the "Send webhook
alerts to a chat" template ("BGV Teams notes - ..." in Hari's flows); their URLs
are `teams_webhooks` in app_settings, with a `test` one that posts to Hari alone
(`python hotsos_agent.py teams --test`). The send is retried every five minutes
until 11, never repeats a chat that already took it, and `teams_notes_sent`
records what happened. No report or no tab by 11: nothing is sent, and the
record says why.

**The Arrival Report reaches the folder by a flow, with a net under it** (14
Nov). "Save Arrival Report to SharePoint" (Hari's Power Automate) saves any
Inbox e-mail with "Arrival" in the subject into Arrival Reports. After the
Outlook outage of 12 Nov its trigger went quiet -- status On, no failed runs,
no runs at all -- and three nights' reports never reached the folder; 14 Nov
was built without one. **Turning the flow off and on** re-registered the
trigger (it then caught up on the missed e-mails). The net is
`arrival_mail.py`: from 22:30 for tomorrow's report, and 00:00-10:30 for
today's, every 20 minutes while the folder has none, the agent opens Outlook
in its `pa-browser` profile (under sharepoint's browser lock), finds the
newest message whose *subject* has "Arrival" and the day's date (the first
m/d in the list entry -- the received time and an older message's received
date come after it) and saves its text as "Arrival Report MM-DD-YYYY (from
Outlook).txt". Its record is `arrival_fetch`; agent_watch says when the file
in use came from Outlook (the flow wants turning off and on), and when
Outlook had no such e-mail either (the front desk hasn't sent it).

**A blocked floor's room with a guest arriving is cleaned and says so**
(Hari, 14 Nov). blocked_rooms keeps it on the plan; the page now also gives
it `blocked_arrival`, so `room_is_unallocated` never holds it back as "may be
clean" (3451F, a buyback, on 15 Nov), and its Notes lead with "Blocked floor
(deep clean) – guest arriving, clean this unit" -- on the sheet, the app and
the phones.

**A new housekeeper can be given a set, easy day** (Hari, 15 Nov):
`borrow_off[<date>]["trainee_rooms"] = [{"name": "Janelly", "mix": {"120": 1,
"70": 1}}, ...]` -- 120 a master, 70 a studio. `carve_trainees` takes exactly
that mix out of the day's Full Cleans before packing, whole apartments only,
no late checkouts or held rooms, fewest pets / early ins / buildings / floors
first, and gives each a chart of their own; `_staff` keeps those charts out
of every pass that deals rooms (fill_from_unstaffed would top a 190-minute
day up to 380) and puts them back for inspectors. Name them in the same
day's `names` too, so a short day never borrows them. The sheet has them on
an "Assign ..." cell (other duty), so both rule checks count trainees as
working. Keyed by date, so it lapses by itself.

**Rooms the dashboard doesn't have can be added for a day** (Hari, 17 Nov):
`borrow_off[<date>]["add_rooms"] = [{"room", "service", "time", "note"}]`.
`add_day_rooms` appends them to the room text in the dashboard's own
columns (status In House, the note in Notes) before `parse_rooms`, so they
are packed, written to the sheet and pushed like any other row; a room the
dashboard already lists is left as it says. First used for the team's
"Sheet5" tab in GC8 Inspections: 53 Daily Service rooms for 18 Nov. The
build's rule check counts them as in the day's list (`generate.added`).

**At 9 PM tomorrow's charts go to Hari's own chat** (HP, 4 Nov).
`hotsos_agent.evening_preview` builds tomorrow as a preview (nothing saved)
from the forecast's room list (`ssrs_rooms_<date>`) and posts one Adaptive
Card -- a row per chart: housekeeper, rooms, minutes, RQS -- then who is
spare, light duty, borrowing, what is still open, whether the Arrival Report
is in. It goes to the `personal` webhook in `teams_webhooks`, else `test`;
`evening_preview_sent` records it, and `python hotsos_agent.py evening
--test` sends one now without touching that record.

**The ENG sheet's cells are written in one style.** `office_scripts/eng_sheet.ts`
sets the workbook's Normal font and size, black, not bold, left and wrapped
on every cell it writes, each step in try/catch so a formatting hiccup never
stops the names being written. The title bar (B2, the corner of the merged
B2:J3) is the exception: date and "Updated" time, bold, 18 pt, centred (Hari,
22 Nov). A payload with `"title_only": true` writes only the title -- for a
day the team has typed the names by hand. Each RQS goes on by full name as
the sheet has it ("Bryan Molina"), with plain Full Clean rooms only -- no
"Full Clean (IH)", no Dust n Vac; the leads come from the staff schedule
as it stands, a blank AM Lead section blanking that row (Hari, 2 Dec). The script the flow
runs is `ENG sheet update.osts` in Hari's OneDrive (Documents/Documents/
Office Scripts): JSON whose `body` is this file. A change reaches the flow
when that `body` is replaced -- done on 4 Nov over SharePoint REST from the
agent's signed-in `pa-browser` profile (stop the agent first; two Chromes
can't share it), keeping `parameterInfo` as it is while `main`'s
signature doesn't change.

**In an Office Script, an array callback must not call Excel when its
result matters** (22 Nov). The runtime makes any function that calls Excel
asynchronous, so `getWorksheets().find(isOurs)` got a Promise back -- always
truthy -- and `find` returned the first tab. The 21 Nov fix for the renamed
"Runner Report " tab did exactly that: three runs on 22 Nov "succeeded"
while writing only their title, over the front desk's heading in "FD Daily
Task List" B2, and the team typed the Runner Report by hand. The script now
loops with `for...of`, refuses to write to a tab without "AM Housepersons"
(B) and "Housekeeping RQS" (F), and logs the tab it chose (Power Automate:
the run's Run script step, raw outputs, `logs`). `forEach` is fine -- its
result is not used. A payload `{"repair_only": true, ...}` runs only those
checks and the guarded one-off repair of that heading.

**The Daily Report chat** (`daily_report.py`, Hari 2 Dec). Two cards a
day to the "Daily Report 📊" group chat (`daily_report` in
`teams_webhooks`, flow "BGV Teams notes - Daily Report"), from the office
PC's loop (`hotsos_agent._report_tick`, once a minute, the module reloaded
each time). **8:00 AM**: the 9 PM card (`teams_notes.preview_card`) on the
day's charts as saved, with who is spare and what is still open. **4:15
PM**: how the day ran, from the Timing tab's marks (`report_timing`) --
six figures on tiles, then the RQS (Full Cleans inspected, average and
longest wait from done to inspected) and the housekeepers (rooms by
service, how many marked started and done within 3 minutes, first start,
the name red after 10:30). Each name carries 🟢🟡🟠🔴 and its figures the
matching colour, each table sorted good to bad (Hari: "all good should be
green, wrong to more wrong in a red gradient"). What he cut and why: every
room with its minutes ("too long and too detailed"), and the
housekeepers' average minutes (most mark started and done together at the
end, so it "doesn't make sense"). Every label says what it counts and for
whom; a tile's value is a bare number, since "50 min" on a narrow tile was
cut to "50 m…". Teams refuses a card past ~28 KB, so `_row` writes only
what differs from the defaults (~600 bytes a row). Each card is sent once
a day (`daily_report_sent`), retried every 5 minutes for two hours, then
"gave up". By hand: `python daily_report.py morning|evening [--date]
[--test]` -- `--test` goes to the test chat and records nothing; without
it the send is recorded, so the loop won't repeat it.

**At 9 PM the room list is pulled fresh** before the preview is built
(`pull_ssrs` for tomorrow, the stored list kept if SSRS fails, and the card
says so). Rooms held off every chart carry why: stayover, P/U model,
unallocated or buyback (may be clean), no guest yet (`teams_notes.why_held`).

## Forecasting a week from the bookings

**Plan a week** used to seed its three numbers — labour minutes, checkouts,
daily services — from the same weekday last week, and a planner typed over
them. The property already publishes the real answer: the Housekeeping
Dashboard runs over a **date range**, and `forecast.read_dashboard` reads it
into per-day workload. The tab now takes that file, shows what each day needs,
and seeds the editor from it where the dates overlap the week being planned.
`staffing.estimate` does the arithmetic, unchanged, so a forecast and a built
schedule cannot drift apart.

Three things about that export, each of which produced wrong numbers first:

- **Column positions move between exports.** Time was column 4 in the
  12 September file and column 3 in the 13–30 one. Every column is found by its
  header label, and the header row is re-read at each date block.
- **The sheet holds more than one table**, and *the same dates appear in each*.
  After the cleaning services come "Housekeeping Hold, UT, Unallocated" and the
  non-clean services. Reading to the end of the file counts the hold list as
  cleaning work; the first pass at this reported 144 rooms for a day the sheet
  says has 131. The cleaning table ends at its `Total Labor (Minutes):` footer,
  and that is where the parser stops.
- **The workbook states its own totals** — `Rooms: N` per day in the header,
  `Daily Labor (Minutes): N` in the footer. They are compared against what was
  counted and any disagreement is surfaced, not smoothed over. On the September
  file the parse matches every day to the digit.

The same uploader reads a single-day export; it simply comes back as one day.

**Housekeepers are counted per job, and rounded per job.** A Full Clean chart
and a Daily Service round are different rounds with different caps, and nobody
works a quarter of one and three quarters of the other — so the estimate
returns `hskp_fc` and `hskp_ds` as whole people and `hskp` is their sum, not
one rounded total. Over 13–30 September that is 294 housekeeper-days against
the 284 the single rounding gave; the ten are days that need both jobs.

**Where the split is known, it is used.** A dashboard export states the Full
Clean and Daily Service minutes separately, and `forecast.py` passes them to
`estimate(fc_minutes=…, ds_minutes=…)`. The `MINUTES_PER_DAILY = 35` assumption
is only for the hand-typed path, where the total is the only number there is —
and it is generous: the September dailies run a median of 28 minutes.

**Inspectors are counted from Full Clean rooms only.** The daily services all
go to RQS 2 — one person, property-wide, whatever the count — so they add a
head, not a ratio. What scales is the checkouts, at the 12–13 an inspector
carries (`INSP_ROOM_MAX` in the scheduler is 13; 12 is the comfortable number
to plan on, and `rqs_tight` uses 13). So the estimate is
`ceil(checkouts / 12) + 1 if there is any daily-service or Dust n Vac work`.

Counting dailies into the divisor, as it used to, asked for **eleven**
inspectors on 15 September — eighteen checkouts and a hundred and seven
dailies — when the floor runs that day on RQS 2 and two others. Over the 13–30
September range it came to 144 inspector-days against 100. It moves the other
way too: a checkout-heavy day with few dailies now costs slightly more, because
RQS 2's round is a whole person rather than something absorbed into a ratio —
27 September goes 11 → 12.

**The sheet's own divisor is not ours, and that is the point.** This dashboard
divides labour minutes by 390 for its "Daily Housekeeper Shifts"; `staffing.py`
splits the minutes between Full Clean and Daily Service and divides each by its
own target. So the two disagree on purpose — more people than the sheet on a
checkout-heavy day (32 against 28.9 on 13 September), fewer on a daily-service
one (11 against 11.6 on the 15th). If they ever agree exactly, something has
been flattened.

**A `data_editor` keeps whatever it was first drawn with.** Loading a forecast
after the table is on screen changes nothing until the widget key changes, so
the key carries a token derived from the parsed file.

## Traps — each of these has already bitten

**A cached function's `_` arguments are not in its cache key** (25 Nov).
Streamlit skips hashing any argument named with a leading underscore -- the
way to pass a big object -- so a change token passed as `_token`, `_tick`,
`_gen` or `_before` did nothing: My Home's name list, My Rooms' duties,
Property's looks and three Roster Import readers served old data until the
ttl, and Roster Import's daily-service shape ignored the week it was asked
for. Name a token without the `_`; tests/test_caches.py fails otherwise.

**The staff history is one shared copy** (25 Nov). My Home and Roster
Import read every stored week flattened -- 59,000 day-rows since August. As
`st.cache_data` every call unpickled its own copy: My Home +36 MB a draw per
phone, Roster Import +154 MB (five calls a run). Both are now
`st.cache_resource(max_entries=2)`: one copy, shared, never changed by a
reader (a person's days are copied before they are folded). My Home keeps it
indexed by person (`_prepared`: by_pid, index, now_section, recent). Don't
change a row you got from either -- copy it. The libraries themselves are
~150 MB; the day's growth was these copies, not code.

**The app warms its caches at start** (warm.py, from auth.init_auth): staff
weeks, overrides, the floor and the name directory, on a thread, once per
process. A first open was Dashboard ~6 s, My Home ~5 s; now ~1.6 s and
~2.3 s.

**Nothing per room may read the database** (25 Nov). My Rooms asked
`hotsos_push.config()` and `room_scores.config()` once per room: 240 reads,
18 s a draw on a manager's 119 rooms, every 20 s refresh. Both are now kept
30 s in memory (`CFG_SECONDS`).

**The red cells are "Late notice"** (Hari, 25 Nov), "Aviso tardío" in
Spanish -- never "no call / no show" on screen. Inside the code the kind is
still `no_call` / `KIND_NOCALL`, and NC / NCNS typed in still count.


**No OR-Tools means quietly worse charts, not an error.** `fcsolve` and
`_ds_fill` are CP-SAT; without `ortools` they log "exact solve skipped ...
No module named 'ortools'" and fall back. The office PC's `.venv` (the web
app on 8502) never had it until 4 Nov, so a Generate pressed there gave Daily
Service rounds of 455/420/290 and an unstaffed 255 where the 5 AM build --
the agent's system Python, which has it -- gives 460/460/460/40. Every Python
that runs the Schedule page needs `requirements.txt` installed, ortools
included; check with `python -c "import ortools"`.

**Never name a module after an installed package.** The agent's alert checker
was `watchdog.py`. Streamlit installs the `watchdog` package and its file
watcher does `from watchdog import events`; the repo root is first on
sys.path, so it got ours, every session failed to start, and the app sat on
its loading skeleton with nothing in the page to say why. It hid for five days
because Streamlit Cloud only restarts the process on a requirements change --
the first one after it landed (15 Oct) took the app down. It is
`agent_watch.py` now. A rename alone does not heal a running server, which
holds the wrong module in `sys.modules`: reboot the app (or change
requirements.txt, which does).

**The front desk's report changes shape, and an empty parse looks like a quiet
day.** `parse_email_notes` required a heading to begin with a letter and end
with a colon. The desk started writing `-Room Moves:` instead of `Room Moves:`,
and the parser captured **nothing at all** — no late checkouts, no pets, no
room moves — without an error, because zero notes is indistinguishable from a
day with no notes. It now matches on a normalised heading (bullets stripped,
punctuation dropped, case flattened) against a table of names each section has
actually gone by, and an *unrecognised* heading still closes the previous
section so its contents cannot be filed under the wrong label. Arrows arrive as
`>`, `->`, `→`, `®` — the last is a Wingdings arrow pasted out of Outlook — and
as a plain hyphen, `3351E - 3141A`, which is how the desk wrote every move on
13 September. The en dash was on the list and the hyphen beside it on the
keyboard was not, so that day's moves vanished without a word. If the format
shifts again, add the spelling to `_NOTE_SECTIONS` or `_ARROW` rather than
touching the loop.

That failure has now happened twice in the same module, both times silently,
and both times only because somebody on the floor noticed something missing. A
parse that finds *no* room moves, *no* late checkouts and *no* pets in a report
that is plainly not empty is worth saying out loud on the page.

**A room code carries exactly one letter.** All 174 codes on the September
sheet do, A through I. So `2232EG` is the desk's shorthand for two doors. The
old expander only split *consecutive* letters, which handled `1010AB` and
`1222EF` and quietly left `2232EG` as a room that does not exist — this
property's lock-offs skip F as often as not. The split is now verified against
`property_map` rather than assumed: it happens only when the whole code is not
a real room and every single-letter part is.

**The dashboard repeats rows, and "possibly clean" is more than Unallocated.**
Sheet Exchange came through twice a day for 2233D for a week, and beside its own
Daily Service; 3020D had a Sheet and two Towel Exchanges. `_drop_duplicate_rows`
in `parse_rooms` keeps one row per job: an exchange goes when the room has any
other service, otherwise the longest one stays. Towel Exchange had no rule and
fell through to Full Clean. Separately, `room_is_unallocated` counts
**Buyback, Buyback** as well as Unallocated, and `build_all_groups` keeps those
Full Cleans out of the packing entirely -- a `CHECK` group (`unalloc_group`,
riding on `verify_group` so nothing assigns it) at the bottom of the screen and
the file. On 4 October that was 13 rooms, 980 minutes, two charts.

**PostgREST rejects unknown columns.** Adding `note_at` to a `room_status` write made
the whole upsert fail with `PGRST204`, so every note typed on the floor was thrown
away. Check the column list above before writing a new field, or put it in
`app_settings`.

**Streamlit binds `on_click` arguments when the widget is drawn.** Passing a text
box's value as an argument sends whatever it held on the *previous* run — empty, for
somebody who types and immediately presses the button. Pass the widget's key and read
`st.session_state[key]` inside the callback.

**`streamlit-sortables` reads its props once, on mount.** New data does not reach a
board that is already on screen, and a changed widget key is not enough because
Streamlit hands the same iframe new arguments. Move the component to a different
position instead — `_remount_slot` cycles three containers.

**Popovers do not close on their own.** Their `key` carries a generation counter
(`mr_gen`); bump it after a change and the next render is a different widget, closed.
A dialog closes reliably but cannot open without a server round-trip, which is too
slow on a phone.

**Use `clock.py`, never `date.today()`.** The host runs UTC and the property does not;
the day rolls over at six in the evening Mountain, and an evening's work files itself
against tomorrow.

**Streamlit's cookie jar is not always a cookie jar.** Under AppTest it is a mock whose
`.get()` returns another mock, which is truthy. `session._cookie_token` insists on a
real string.

**The app hides its own chrome, and nearly lost the sidebar with it.** The button that
reopens a collapsed sidebar lives inside `[data-testid="stToolbar"]`; hiding that
toolbar hid the button. Empty the toolbar by name instead of switching it off.

**Every page needs a width cap, and they should be the same one.** Admin was
capped at 1100 and My Home at 1180; the scheduler, roster and dashboard were far
wider and My Rooms and Property had no cap at all, so they took Streamlit's wide
default and stretched across a big monitor. HP reported exactly that split —
those two pages fine, every other one "zoomed in". They are all
`max-width:min(1200px,97%)` now (My Rooms 1100, since it is a phone page). The
`min()` matters: a bare pixel cap cannot promise to stay inside a small window.

Two ways to set this and miss. `cleaning_scheduler.py` states `.block-container`
twice — once at ~194 and again in the light theme at ~554 — and the second
silently wins. And `pages/6_Property.py` has no page-level stylesheet of its own;
its `PLAN_CSS` renders only in the 2-D view, so a rule put there leaves the 3-D
view uncapped.

**Measure the layout, do not reason about it.** Playwright against a local
instance settles in a minute what a screenshot cannot: `document.scrollWidth`
against `clientWidth` says whether anything really overflows, and walking every
element's `getBoundingClientRect` names the one that does. It cost a wrong guess
here — the top nav looked like the culprit and measurably was not.

**A cookie written from the page has a life the browser decides.** Safari on
iOS caps a script-set cookie at seven days and drops it whether or not the app
is being used, so a sign-in that is never renewed dies in a week, phones first.
`ensure_cookie` used to stop as soon as the browser was carrying the cookie,
which is precisely when it needed to start again. It now rewrites the cookie and
pushes the record's expiry out once per browser session, so anyone opening the
app in a normal week stays signed in. Do not "optimise" that write away.

**One key at a time is what makes a page slow.** Every `_load_key` is its own
round trip to Supabase, about eighty milliseconds. The roster page asked for
weeks one at a time and asked 175 times on a cold load — eight of its nine
seconds — and `staff_file_info`, whose docstring said it avoided pulling the
1.8 MB workbook blob, read the whole record anyway, five times a load. Both are
batched now: `_weeks_all` reads every week in one query and the writers empty it,
and the workbook's name and date live under their own small key. Measured: 190
settings reads to 15, and the page from 19.7s to 6.6s cold. Reach for
`_like_keys` before a loop of `_load_key`.

**Read only what changed -- and a write must drop its copy.** `db.load_full_schedule`,
`get_room_statuses` and `_load_key` (for the records in `CACHED_KEYS`) ask for
`updated_at` first and download only when it moved; staff weeks download only the
weeks whose stamp changed. October's data sent was on pace for 2.1 GB of the free
5 GB, and most of it was the office agent re-reading things that had not changed
(the status mirror read the staff directory once per room, every two minutes:
a quarter of the total on its own). Measured 20 Oct: a mirror pass 102 KB to
1.6 KB, a My Rooms refresh 20 KB to 0.6 KB, a staff-week change 608 KB to 7 KB.
It rests on two things. The `updated_at` triggers (`supabase_setup.sql` for
`schedule_full` and `app_settings`; `room_status`'s checked against its own rows,
and re-read in full every five minutes anyway). And every write path in `db.py`
dropping its cached copy (`_SCHED_CACHE`, `_STATUS_CACHE`, `_KEY_CACHE`): a new
write function that skips that shows the process that wrote it its old data.
The office agent also reads all four request keys in one call (`_load_keys`),
every 30 s overnight instead of 5.

**Test the page, not the function.** `group_card_html` had been dead for a
while, and a "minutes of walking" badge was added to it, verified by calling the
function directly, and shipped — where nobody could ever see it. A test that
imports a function and asserts on its output proves the function works, not that
anything runs it.

**A deploy does not reload an imported module.** Streamlit re-reads a *page* file
on every rerun, but `import db` comes back from `sys.modules`. A process that was
already running when a deploy lands therefore runs the **new page against the old
db**, and a page calling a `db` function added in that same deploy dies with
`AttributeError: module 'db' has no attribute ...` until somebody reboots the
app. It happened to the dashboard. Rebooting fixes it; so does reaching the new
function through `getattr(db, "name", None)` with a fallback, which is what
`_stored_days` in `pages/1_Dashboard.py` does. Adding a `db` function and calling
it from a page in the same commit is the shape to watch for.

Sign-in is kept fresh the same way: the main page calls `fresh.latest("session", "auth")`
before `auth.init_auth()`. The URL-token fix sat on disk for a day while the live
process kept the cookie-only `session.py`, and phones kept being signed out (7 Nov).

The menu is now kept fresh: every page calls `fresh.latest("i18n", "ui")` before
`ui.topnav`, which reloads those two when their file changed since the process
loaded them. That was the menu that went days without its Report link. Any other
module a page needs at its newest belongs in that call (dependencies first), or
gets a version check like `report_data.VERSION` in the Report page.

**The menu has its own container, and its CSS outranks every page's.** Pages
restyle rows and columns wholesale on a phone -- Dashboard, Admin and Roster
Import stack every row; the Schedule page kept any row of buttons on one line,
which ran the menu (it holds two buttons) out past its border. `ui.topnav` draws
the menu inside `st.container(key="bgvnav")`, and every menu rule is scoped with
`:is(.st-key-bgvnav,#bgvnav)` -- the id never matches; it gives the selector an
id's weight. Below 820px the menu is a grid, three across on a phone; above, one
1050px bar on every page but the Schedule page, whose sidebar takes part of the
window. A page-wide rule for rows or columns can't reach it, and doesn't need to.

**On a phone the menu is a Material 3 top app bar, and a bottom bar** (HP, 4
Nov). The grid above took the whole first screen. Below 821px `ui._phone_nav`
draws a top bar (`bgvnavm`: page title, language, a ☰ popover with every page
and Sign out) and, for four pages or fewer, a fixed bottom bar (`bgvnavb`);
the grid is hidden. Both are drawn on every page and hidden by CSS on a
computer. Three things bit while building it: Streamlit's empty header strip
covered the top bar and swallowed taps on ☰ (it is height 0 and
`pointer-events:none` on a phone now); every markdown block that only holds a
`<style>` still took a 15px row gap (hidden now, app-wide); and Dashboard,
Admin and Roster Import set `flex-direction:column` on every row, so the bar's
rules set `row` back. My Rooms and My Home follow the same look: tonal
surfaces, Roboto Flex, the room to do next on its own card ("Up next", only
for the person cleaning it), finished rooms as one-line rows under "Done", and
each room's status button kept beside its card on a phone (the
`st-key-tkrow_` container per row) instead of on a row of its own.

**My Home opens on today** (HP, 4 Nov). In order: a Today card (the shift,
the area, and -- for someone with rooms -- My Rooms' numbers with a link to
it), a notice when the sheet changed one of their coming days since they last
pressed Got it, tomorrow and the next day off (or back to work), the schedule
one week at a time with what each code means, and one month's figures. The
old counts, period filter, charts and day table are behind "My full record".
The notice reads `staff_changes` in app_settings, which `roster_sync.save`
appends to (`log_changes`: today-and-later cells only, 14 days kept) -- the
meta row's `last_diff` is overwritten by each sync, so it could not serve.
What someone has acknowledged is `staffchg_seen_<username>`. Edits made in
the app (staff_overrides) are not logged yet. **Every word a housekeeper
reads is in i18n** -- My Home, My Rooms (room tags, the day strip's summary,
dates) and Profile (the role): a page with English left in it read as
half-translated to a Spanish-speaking team. The sheet's own words ("Daily
service", "Building 2") and roster_import's task meanings are translated on
the page, keyed by the English, so an older roster_import still gets them.

**My Home and My Rooms were laid out again on 11 Nov** (HP: the app is the
team's only place to see which days they work). My Home, in order: a Today
card (keyed container `hmtoday`, so the My Rooms button sits inside it: the
shift, the rooms, today's RQS 1 and 2 off the staff sheet, and Pico, a waving
peak that is CSS on an inline SVG); the change notice, **shown once** -- it is
marked seen as it is drawn, and "a new visit" is the full record's `mh_grain`
radio having no state, since Streamlit drops widget state when another page is
shown, so that radio must keep being drawn on every run; tomorrow and the next
change; a calendar of every posted day over a day-by-day list from today; and
the Work days counts (this week, next week, the month so far -- today counts as
still to work). The counts are drawn twice, `hm-wide` in the left column and
`hm-narrow` under the schedule, and CSS shows one. Three things to know before
touching either page: **a markdown block eats the 15px gap under it**
(Streamlit pulls its container up a rem), so every HTML card carries its own
`margin-bottom:16px`; **a popover's button is named by
`[data-testid="stPopoverButton"]`**, not `>div>button` -- Streamlit 1.62 nests
it a level deeper, and My Rooms' status button had silently lost its styling;
and the status button's key ends `_is-<status>`, which is how it takes the
status's tint. On My Rooms, `_watch()` is called last so its line sits at the
foot. **Opening My Home as a real account now uses up that person's change
notice**: test with `db._upsert_key` stubbed (a throwaway entry script that
sets the session and `st.switch_page`s, on another port, is the way to
screenshot a page as somebody).

**My Home finds a person by name, and a first name alone is not a person.**
`roster_import.match_person` used to fall back to the first sheet row with the
same first name: "Luis Rendon" got Luis Urbina's week, "David Galeano" David
Serrano's, and "Edgar Onofre Moran" Edgar Martinez's (23 Oct). Where both
sides carry a surname or an initial they must now agree, and a bare first
name on the sheet is refused when the name directory says it is somebody
else (`staff_directory` "Edgar" -> Edgar Martinez). Somebody still unmatched
gets an empty "pick your name" list -- it used to open on the first name in
it, so they were shown Adrian Lopez's week. Replayed over every account, the
stricter match changed exactly those two, both for the better.

**One person, every row, and the chart's name, not the sign-in's.** The
sheet keeps somebody who works two sections as two rows ("Federico Lopez"
and "Federico Lopez · Houseperson PM"), and `people_index` gives each its own
pid; My Home now gathers every row with the same name before the " · " onto
the matched person, so Federico's PM days, Leonardo's overnights and Susan's
second shift reach them (23 Oct). The Schedule page's housekeeper view
compared the display name to the chart's housekeeper exactly and showed
"Senia" 0 rooms beside her four on Senia Fernandez's chart; it now matches
with `assignments.match_name`, as My Rooms does.

**One name per person, current staff only** (Hari, 25 Nov). The sheet wrote
"Luis Urbina" for two years, then "Luis U." one week and "Luis U" the next:
each became a person of its own -- in the 5 AM build's roster (his full name
marked absent beside the short one present) and on My Home (his week "not on
the sheet"). `staff_names.full` now ignores case, spacing and a trailing dot;
`staff_names.canon` gives the one name a person goes by (the approved table,
else the single person a first name or a first name and initial can be among
the table and HotSOS's attendants -- a full surname is never swapped, so "Ana
Centeno" is not "Ana Caisa"); `one_name_each` puts every spelling and section
of a person under that name and one pid. My Home's picker lists only people
on the sheet in the last four weeks or ahead, minus `staff_left`, as plain
names (~200 entries to ~85), and its rows refresh as soon as any week is saved
(the weeks' version marker is in the cache key; it used to wait five minutes
when nothing counted had changed). The approved table took the short forms
then in use (90 names), so imports store full names; first names only
(Matilda, Karla, Gerardo, Steven...) wait for their surnames.

**Test what a person does.** Two bugs survived a passing test because the test
committed a value with a rerun before clicking, which nobody does.

**Declare a component in a module, never in a page.** `declare_component`
names the component after the module that calls it, and a page Streamlit runs
from `pages/` is not a module it can find. The Report page declared its table
in the page, passed every local test -- AppTest and `runpy` both run a page as
a script -- and on the live app raised "module is None. This should never
happen." for everyone who opened it. `report_table.py` declares it now. To
test a page the way the app runs it, sign in from a throwaway main script and
`st.switch_page` to it.

## The Report's Timing tab

**Who marks HotSOS on time** (`report_timing.py`, HP 18 October). The
Report page has two tabs; Timing reads the HotSOS mirror (`room_status`),
not the sheet, so it needs no sync. `started_at` and `cleaned_at` are
HotSOS's own times off the attendants' timeline; `inspected_at` is when the
mirror first saw the room inspected (HotSOS keeps no time for it), so it is
good to about two minutes, and the RQS is the app chart's inspector. Marks
start on 9 October, with gaps on days the office PC was off.

The flags, named at the top of the module: a first start after 10:30;
**marked together** (start and done within 3 minutes on a room with
minutes -- three rooms in ten on 17 October, the room cleaned first and
marked after); **left open** (done more than twice the room's minutes after
start); inspected with no done mark; and done to inspected over 60 minutes.
Dust n Vac has no minutes and is never judged.

**The RQS side is Full Clean only** (`report_timing.full_clean`, HP 28
October): the RQS chart and table, Wait for RQS and Waiting now count "Full
Clean" and "Full Clean (IH)" rooms. RQS 2's Daily Service and Dust n Vac
round is property-wide by design, and listed beside the Full Clean
inspectors it read as the same job; someone who only did that round
(David Serrano, 22-28 Oct) is no longer listed. The housekeepers' side and
Every room still show every service.

**P/U models, stayovers and deposited rooms are never an RQS's inspection**
(HP, 5 Nov). The sheet types them "Full Clean" with an RQS beside them, so
the Service cell alone credited 182 of them to RQS. `report_data.held` reads
Current Guest ("P/U Models", "Deposit, Deposit") and Notes ("Stayover") into a
fifth field of each synced row; the Rooms tab lists them under what the
numbers leave out (`in_held`), and the Timing tab's RQS side uses
`report_timing.inspection`. They come off the housekeepers' counts too
(Full Clean rows only: a Daily Service stayover is real work).

## The rule check — `schedule_audit.py` and `tests/`

Every hard rule, checked in one place on what actually came out: every room on
exactly one chart, Full Clean chart rules (fcpack), an apartment never split
between people, each **person's whole day** within its cap (Daily Service cap if
they hold a Daily Service round, else 380), nobody's Full Clean in buildings 2
and 3, no Daily Service round in 2 and 3 when there is more than one round, RQS
rounds within 13 Full Clean rooms and off the 2/3 line, held-back charts with
nobody on them. Findings are `rule` (a bug or a bad hand edit), `staff` (not
enough people scheduled — not the plan's fault) or `note` (crossings the day
needs). Its limits must match the page's; a test fails if they drift.

It runs on every build: `daily_build.generate.audit` (5 AM build logs
`rule check` / `RULE:` lines), the page's Generate (red "Rule broken" lines),
the 9 PM card ("Rule check" section), the forecast (`rules` per day, logged),
and the watchdog checks **today's saved charts every 10 minutes** 5:25–20:00, so
a sheet edit, a HotSOS move or a hand change that breaks a rule is e-mailed.

Born 6–7 Nov from three breaks nobody saw until HP read the evening card: Full
Clean crossings to save one person (fcsolve step 3), a Daily Service round in
2 and 3 (`_ds_fill`), and a side chart filled as if it were the person's day —
705 minutes (`fill_from_unstaffed` now counts the person). The same sweep found
the manager day-rules (`overflow_to_rqs12`, `move_inspections`, `leftover_to`)
running *after* `assign_inspectors`' rule-23 repair with no check of their own,
held-back rooms HotSOS gave somebody keeping the held-back flag (`app_sync._kind`),
and `daily_build.generate` returning the page's already-loaded charts when the
page refused to generate ("No housekeepers marked as present") — it now raises.

Tests: `.venv\Scripts\python -m unittest discover -s tests -v` (~4 min; the
packing tests run the page's own functions via `daily_build.borrow` /
`forecast_sim.pack_day` on 7 and 8 Nov, guests pseudonymised in `tests/fixtures`).
Run them after any change to packing or staffing. Solver limits: the wall clock
must sit well above the deterministic limit (fcsolve `STEP_WALL`, `_ds_fill`
uses `interleave_search`), or a busy PC changes the charts.

## Agreed but not built

**The front desk's late checkouts into GC8 Inspections** (Hari, 21 Nov). He asked for a desk late checkout to land in the room's Notes on the day's tab as well as on the phones. The tab is open in Excel Online all day, so the office PC can't write the synced file; it needs what the ENG sheet has -- a file in an outbox folder, a Power Automate flow, an Office Script that edits only that room's Notes cell. A folder of its own: the ENG flow fires on any file created in App Outbox. `frontdesk.SHEET_KEY_PREFIX` is reserved for the record of what was written.

`docs/inspection-scoring.md` — the RQS inspection checklist and the per-housekeeper
score that rolls up weekly, monthly and yearly. Two lists (studio for 70-minute rooms,
one shared list for 120 and 140), yes/no and 1-to-5 questions. HP is writing the
questions; the shape is settled, the content is not, and the doc lists the six
questions to ask before starting. It needs a real Supabase table, which is the one
part somebody has to run SQL for.

## Conventions

Language: `i18n.install()` in `ui.py` wraps Streamlit's text calls, so a label in
`i18n_es.ES` is translated on its way to the screen without touching the call site.
Dropdown **options** are deliberately not translated — the code compares against them.

Comments say *why*, not what. Several in here are load-bearing: they record a fault
that looked like a design choice.

Times shown to people are property-local; timestamps stored are ISO with an offset.
