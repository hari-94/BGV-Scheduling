"""
daily_report.py — the "Daily Report 📊" Teams chat (Hari, 2 Dec 2026).

Two cards a day, posted by the office PC's loop (hotsos_agent._report_tick):

  * 8:00 AM, the day's final charts: the 9 PM preview's card
    (teams_notes.preview_card) on the charts as saved -- the 5 AM build
    after the push, kept in line with HotSOS through the day -- with who
    is on the sheet but has no rooms and what is still open.
  * 4:15 PM, how the day ran, from the HotSOS marks the Report page's
    Timing tab reads (report_timing): five figures on tiles, then for each
    RQS how long their finished Full Clean rooms waited to be inspected
    (average, and the longest with its room), and for each housekeeper
    their rooms by service, how many they marked started and done at the
    same time, and their first start -- red after 10:30 (Hari, 2 Dec; no
    minutes per room: most mark started and done together at the end, so
    an average "doesn't make sense"). Each name has a 🟢🟡🟠🔴 icon and its
    figures are coloured the same way (ICON, COLOR, WAIT_STEPS, OFF_STEPS).

Each is sent once a day; a failed send is tried again each pass for two
hours, then recorded as given up (`daily_report_sent`). `--test` sends to
the test chat and records nothing. No Streamlit.
"""
import datetime as _dt
import statistics

import clock
import report_timing as rt

CHAT = "daily_report"                    # its address in teams_webhooks
SENT_KEY = "daily_report_sent"           # {date, morning: {...}, evening: {...}}
DUE = {"morning": (8, 0), "evening": (16, 15)}
GIVE_UP_MIN = 120

# How far off a figure is, 0 (good) to 3 (furthest off): an icon and a text
# colour each (Hari, 2 Dec: "all good should be green, wrong to more wrong
# in a red gradient"). Teams has three text colours, so the icons carry the
# steps between them.
ICON = ("🟢", "🟡", "🟠", "🔴")
COLOR = ("Good", "Warning", "Warning", "Attention")
WAIT_STEPS = (rt.WAIT_SOON, 45, rt.WAIT_LATE)   # minutes done -> inspected: the Report's 30 and 60
OFF_STEPS = (0, 0.25, 0.5)                      # share of a housekeeper's rooms marked at once


def grade(v, steps):
    """0 up to the first step, 1 past it, ... 3 past the last; None stays None."""
    return None if v is None else sum(1 for s in steps if v > s)


# ── 8 AM: the day's final charts ─────────────────────────────────────────────
def _people(iso):
    """Who the staff sheet has on that day (roster_import's people)."""
    import db
    import roster_import as ri
    wk = ri.find_week_key(db.staff_week_keys(), iso)
    if not wk:
        return []
    eff, _ = ri.apply_overrides(db.load_staff_week(wk), db.load_staff_overrides() or {}, wk)
    return ri.week_to_people(eff, iso)


def morning_extras(groups, people):
    """The 9 PM card's "Anyone extra" and "Still open", for the day's charts."""
    import re
    import roster_import as ri
    import teams_notes as tn
    norm = lambda s: re.sub(r"\s+", " ", str(s or "")).strip().lower()
    on_hk = {norm(g.get("housekeeper")) for g in groups}
    on_rqs = {norm(g.get("inspector")) for g in groups}
    spare_hk = sorted(p["name"] for p in people if p["group"] == "hk"
                      and p["kind"] in ri.PRESENT_KINDS and norm(p["name"]) not in on_hk)
    spare_rqs = sorted(p["name"] for p in people if p["group"] == "rqs"
                       and p["kind"] in ri.PRESENT_KINDS and norm(p["name"]) not in on_rqs)
    real = [g for g in groups if g.get("rooms") and not g.get("verify_group")]
    open_ = [f"{tn._SVC_SHORT.get(g.get('service_type'), '')} "
             f"{sum(r.get('time', 0) or 0 for r in g['rooms'])} min "
             f"({', '.join(str(r.get('room')) for r in g['rooms'])})"
             for g in real if not g.get("dv_rqs2")
             and (not g.get("housekeeper") or str(g["housekeeper"]).startswith(("Need", "No HK")))]
    no_rqs = sum(1 for g in real if str(g.get("inspector") or "").startswith("Inspector "))
    return {
        "Anyone extra": ([f"Housekeepers with no rooms: {', '.join(spare_hk)}"] if spare_hk else [])
                        + ([f"RQS with no round: {', '.join(spare_rqs)}"] if spare_rqs else []),
        "Still open": open_ + ([f"{no_rqs} chart(s) with no RQS"] if no_rqs else []),
    }


def morning_card(day, groups, people, now=None):
    import teams_notes as tn
    now = now or clock.now()
    return tn.preview_card(
        day, groups, morning_extras(groups, people),
        title=f"📋 Today · {day:%a %b} {day.day} — the day's charts",
        note=f"The charts as they stand at {_hhmm(now)}; they follow HotSOS through the day.")


# ── 4:15 PM: how the day ran ─────────────────────────────────────────────────
def _hhmm(t):
    return f"{t:%I:%M}".lstrip("0") + (" AM" if t.hour < 12 else " PM")


def rqs_rows(recs):
    """Per RQS, their finished Full Clean rooms (report_timing.inspection:
    no P/U models, stayovers or deposits; not RQS 2's Dust n Vac round):
    how many are inspected, the average and longest wait from done to
    inspected, and how many are still waiting."""
    by = {}
    for x in recs:
        if (x["rqs"] and not x["rqs"].startswith("Inspector ") and rt.inspection(x)
                and (x["done"] or x["inspected"])):
            by.setdefault(x["rqs"], []).append(x)
    out = []
    for name, xs in sorted(by.items()):
        waits = [(x["wait"], x["room"]) for x in xs if x["wait"] is not None and x["wait"] >= 0]
        out.append({"name": name, "ready": len(xs),
                    "inspected": sum(1 for x in xs if x["inspected"]),
                    "waits": [w for w, _ in waits],
                    "avg": statistics.mean(w for w, _ in waits) if waits else None,
                    "longest": max(waits) if waits else None,
                    "waiting": sum(1 for x in xs if x["waiting"] is not None)})
    return out


def hk_rows(recs):
    """Per housekeeper, the rooms they finished: how many of each service
    (`services`, FC / IH / DS / DV), how many of the ones with minutes were
    marked started and done at the same time (`together`, of `judged`:
    report_timing's 3 minutes; Dust n Vac has no minutes and is never
    judged), and their first start of the day, `late` after 10:30
    (report_timing.FIRST_START_LATE, as the Report's late starts).

    P/U models, stayovers and deposits are left out, as the Report page
    does, and so is anyone who is an RQS today -- RQS 2 holds the Dust n
    Vac round in HotSOS, which made them a "housekeeper" of 19 rooms (2 Dec
    sample)."""
    import teams_notes as tn
    norm = lambda s: " ".join(str(s or "").lower().split())
    rqs = {norm(x["rqs"]) for x in recs if x["rqs"]}
    by = {}
    for x in recs:
        if x["hk"] and norm(x["hk"]) not in rqs and not (rt.full_clean(x) and x.get("held")):
            by.setdefault(x["hk"], []).append(x)
    order = list(tn._SVC_SHORT.values())
    out = []
    for name, xs in sorted(by.items()):
        done = [x for x in xs if x["done"] or x["inspected"]]
        services = {}
        for x in done:
            k = tn._SVC_SHORT.get(x["service"], x["service"] or "?")
            services[k] = services.get(k, 0) + 1
        judged = [x for x in done if x["std"] > 0 and "dust" not in x["service"].lower()]
        starts = [x["start"] for x in xs if x["start"]]
        first = min(starts) if starts else None
        out.append({"name": name, "done": len(done),
                    "services": sorted(services.items(),
                                       key=lambda kv: (order.index(kv[0]) if kv[0] in order else 9, kv[0])),
                    "judged": len(judged), "together": sum(1 for x in judged if x["together"]),
                    "first": first, "late": bool(first and first.time() > rt.FIRST_START_LATE)})
    return out


def _cell(text, g=None):
    """A table cell: plain, or coloured by its grade (the worst two bold)."""
    if g is None:
        return {"text": text}
    return dict({"text": text, "color": COLOR[g]}, **({"weight": "Bolder"} if g >= 2 else {}))


def _row(cells, widths, bold=False, sep=False):
    """Only what differs from Teams' defaults is written: a message is
    refused past about 28 KB, and a full day is ~35 rows (2 Dec: 14
    housekeepers came to 22 KB with every default spelled out)."""
    cells = [c if isinstance(c, dict) else {"text": c} for c in cells]
    cols = []
    for c, w in zip(cells, widths):
        tb = {"type": "TextBlock", "text": c["text"], "wrap": True, "size": "Small"}
        if c.get("color"):
            tb["color"] = c["color"]
        if bold or c.get("weight"):
            tb["weight"] = "Bolder"
        cols.append({"type": "Column", "width": w, "items": [tb]})
    return dict({"type": "ColumnSet", "spacing": "Small", "columns": cols},
                **({"separator": True} if sep else {}))


def _tiles(rows):
    """Figures on shaded tiles, three to a row: (label, value, grade). The
    value is a bare number -- its unit goes in the label -- so it never
    has to be cut short ("50 min" on five tiles to a row came out as "50 …"
    on a phone, 2 Dec)."""
    return [{"type": "ColumnSet", "spacing": "Small", "columns": [
        {"type": "Column", "width": 1, "style": "emphasis", "items": [
            dict({"type": "TextBlock", "text": value, "size": "ExtraLarge", "weight": "Bolder",
                  "horizontalAlignment": "Center", "wrap": True},
                 **({"color": COLOR[g]} if g is not None else {})),
            {"type": "TextBlock", "text": label, "size": "Small", "isSubtle": True,
             "horizontalAlignment": "Center", "spacing": "None", "wrap": True}]}
        for label, value, g in row]} for row in rows]


def _heading(text):
    return {"type": "TextBlock", "text": text, "weight": "Bolder", "color": "Accent",
            "spacing": "Large", "separator": True, "wrap": True}


def _start(t):
    """A first start: "9:59", "11:19", "12:05 PM" -- short enough for a
    phone's column (mornings need no AM)."""
    return f"{t:%I:%M}".lstrip("0") + (" PM" if t.hour >= 12 else "")


def evening_card(day, recs, now=None):
    """Six figures, then two short tables, names and numbers only (Hari,
    2 Dec: the first sample, every room with its minutes, was "too long and
    too detailed"), each name with its 🟢-🔴 icon and its figures coloured
    (same day: "different icon and text color to highlight the report"),
    good to bad (same day: "sort the names green to red"). Columns are few
    and their cells short, so nothing is broken mid-word on a phone."""
    def m(v):
        return f"{round(v)} min" if v is not None else "—"

    def longest(t):
        return f"{t[0]} min · {t[1]}" if t else "—"     # the minutes and the room

    rq = rqs_rows(recs)
    for r in rq:
        r["g"] = grade(r["avg"], WAIT_STEPS)
    rq.sort(key=lambda r: (4 if r["g"] is None else r["g"], r["avg"] or 0, r["name"]))
    hk = [r for r in hk_rows(recs) if r["done"]]
    for r in hk:
        r["share"] = r["together"] / r["judged"] if r["judged"] else 0
        r["g"] = grade(r["share"], OFF_STEPS) if r["judged"] else None
    hk.sort(key=lambda r: (r["g"] or 0, r["late"], r["share"], r["name"]))

    waits = [w for r in rq for w in r["waits"]]
    avg_wait = statistics.mean(waits) if waits else None
    judged, together = sum(r["judged"] for r in hk), sum(r["together"] for r in hk)
    late = sum(1 for r in hk if r["late"])
    still = sum(r["waiting"] for r in rq)
    body = [{"type": "TextBlock", "size": "Large", "weight": "Bolder", "wrap": True,
             "text": f"📊 End of day · {day:%a %b} {day.day}"}]
    body += _tiles([
        [("🧹 Rooms cleaned by housekeepers", str(sum(r["done"] for r in hk)), None),
         ("✅ Full Cleans inspected by RQS", str(sum(r["inspected"] for r in rq)), None),
         ("⏱️ Avg minutes a cleaned room waited for its RQS",
          str(round(avg_wait)) if avg_wait is not None else "—", grade(avg_wait, WAIT_STEPS))],
        [("⚡ Rooms marked started and done at the same time", str(together),
          grade(together / judged if judged else None, OFF_STEPS)),
         ("⏰ Housekeepers who started after 10:30", str(late), 3 if late else 0),
         ("⏳ Cleaned rooms not inspected yet", str(still), 3 if still else 0)]])

    w = (38, 14, 20, 28)
    body += [_heading("🔍 RQS — Full Cleans inspected, and how long each waited after the "
                      "housekeeper marked it done"),
             _row(["RQS", "Rooms", "Avg wait", "Longest wait"], w, bold=True)]
    for r in rq:
        body.append(_row([f"{ICON[r['g']] if r['g'] is not None else '⚪'} {r['name']}",
                          str(r["inspected"]), _cell(m(r["avg"]), r["g"]),
                          _cell(longest(r["longest"]),
                                grade(r["longest"][0], WAIT_STEPS) if r["longest"] else None)], w))

    w = (38, 30, 16, 16)
    body += [_heading("🧹 Housekeepers — rooms done, how they were marked in HotSOS, first start"),
             _row(["Housekeeper", "Rooms", "Same time", "First start"], w, bold=True)]
    for r in hk:
        name = f"{ICON[r['g']] if r['g'] is not None else '⚪'} {r['name']}"
        body.append(_row([
            _cell(name, 3) if r["late"] else name,
            f"**{r['done']}** · " + ", ".join(f"{k} {n}" if len(r["services"]) > 1 else k
                                              for k, n in r["services"]),
            _cell(f"{r['together']}/{r['judged']}" if r["judged"] else "—", r["g"]),
            (_cell(f"⏰ {_start(r['first'])}", 3) if r["late"]
             else _start(r["first"]) if r["first"] else "—")], w))
    body.append({"type": "TextBlock", "size": "Small", "isSubtle": True, "wrap": True,
                 "spacing": "Large", "separator": True,
                 "text": "How to read it — each table runs best to worst, 🟢 good to 🔴 furthest off.\n\n"
                         "• **Wait** (RQS): minutes from the housekeeper marking a Full Clean done in "
                         "HotSOS to the RQS inspecting it. 🟢 up to 30, 🟡 45, 🟠 60, 🔴 over 60.\n"
                         "• **Same time** (housekeepers): rooms marked started and done within 3 "
                         "minutes of each other — marked after cleaning, not as it happened. "
                         "🟢 none, 🟡 up to a quarter of their rooms, 🟠 half, 🔴 more.\n"
                         "• **Red name ⏰**: their first room was started after 10:30.\n"
                         "• FC Full Clean · IH Full Clean (IH) · DS Daily Service · DV Dust n Vac."})
    return {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard",
            "version": "1.4", "msteams": {"width": "Full"}, "body": body}


# ── building and sending ─────────────────────────────────────────────────────
def card(kind, day, now=None):
    import db
    now = now or clock.now()
    iso = day.isoformat()
    if kind == "morning":
        groups = (db.load_full_schedule(iso) or {}).get("groups_data") or []
        if not groups:
            raise LookupError(f"no charts saved for {iso} yet")
        return morning_card(day, groups, _people(iso), now)
    import report_timing as rt
    rows, plan = rt.load(db, day, day)
    return evening_card(day, rt.rooms(rows, plan, now), now)


def _record(kind, day, res):
    import db
    rec = db._load_key(SENT_KEY) or {}
    if rec.get("date") != str(day):
        rec = {"date": str(day)}
    rec[kind] = res
    db._upsert_key(SENT_KEY, rec)


def send(kind, day=None, test=False, log=print):
    """Build and post one card; a real send (not --test) is recorded under
    SENT_KEY, so the loop doesn't send it again. Returns {status, http, why, at}."""
    import db
    import teams_notes as tn
    day = day or clock.today()
    hooks = db._load_key(tn.WEBHOOKS_KEY) or {}
    url = hooks.get("test" if test else CHAT)
    if not url:
        return {"status": "no address", "why": f"no '{'test' if test else CHAT}' address in teams_webhooks"}
    try:
        c = card(kind, day)
    except LookupError as ex:
        res = {"status": "waiting", "why": str(ex), "at": clock.stamp()}
    else:
        if test:
            c["body"].insert(0, {"type": "TextBlock", "text": "SAMPLE — for Daily Report 📊",
                                 "color": "Attention", "weight": "Bolder", "size": "Small"})
        st, body = tn.post(url, None, card=c)
        log(f"daily report {kind} {day} -> {'test chat' if test else 'Daily Report'}: HTTP {st}")
        res = {"status": "sent" if 200 <= st < 300 else "failed", "http": st,
               "why": None if 200 <= st < 300 else body[:200], "at": clock.stamp()}
    if not test:
        _record(kind, day, res)
    return res


def tick(done, now=None, log=print):
    """From the agent's loop. `done` is {kind: date sent} kept by the agent,
    so nothing is read from the database until a card is due. A failed or
    waiting send is tried again 5 minutes later, for GIVE_UP_MIN. Returns it."""
    import db
    now = now or clock.now()
    today = str(now.date())
    mins = now.hour * 60 + now.minute
    for kind, (h, m) in DUE.items():
        late = mins - (h * 60 + m)
        if late < 0 or done.get(kind) == today:
            continue
        rec = db._load_key(SENT_KEY) or {}
        cur = (rec.get(kind) or {}) if rec.get("date") == today else {}
        if cur.get("status") in ("sent", "gave up"):
            done[kind] = today
            continue
        if late > GIVE_UP_MIN:
            _record(kind, now.date(), {"status": "gave up", "at": clock.stamp(), "why": cur.get("why")})
            done[kind] = today
            continue
        try:
            age = (now - _dt.datetime.fromisoformat(cur["at"])).total_seconds()
        except (KeyError, TypeError, ValueError):
            age = None
        if age is not None and age < 300:
            continue                            # tried less than 5 minutes ago
        if send(kind, now.date(), log=log)["status"] == "sent":
            done[kind] = today
    return done


if __name__ == "__main__":
    import argparse
    import sys
    ap = argparse.ArgumentParser(description="Daily Report cards")
    ap.add_argument("kind", choices=["morning", "evening"])
    ap.add_argument("--date", default=None)
    ap.add_argument("--test", action="store_true", help="to the test chat, nothing recorded")
    a = ap.parse_args()
    sys.stdout.reconfigure(encoding="utf-8")
    print(send(a.kind, _dt.date.fromisoformat(a.date) if a.date else None, test=a.test))
