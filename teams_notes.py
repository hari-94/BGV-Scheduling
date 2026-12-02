"""
teams_notes.py — the morning's Arrival Report notes, posted to two Teams chats.

Once the day's sheet is set, the floor needs what the front desk sent the
night before, cut two ways:

  * "GC8 AM Houseperson 7am -3pm": what to carry up -- room moves, cribs,
    highchairs, rollaways, special requests, dogs -- room numbers only;
  * "GC8 - Housekeeping": what to clean or inspect differently -- VIPs, moves,
    stayovers, robes, celebrations, early ins, late arrivals, late checkouts --
    each room with the housekeeper and the RQS the sheet gives it today.

The desk's own lines are kept under their own headings (the heading names are
arrival_sections.py, shared with the Schedule page), so nothing the desk wrote
is reworded on the way.

Teams: each chat has a "Send webhook alerts to a chat" workflow (Teams >
Workflows); its URL takes an Adaptive Card and posts it as "Workflows". No
premium licence, no admin, and no office PC: anything that can make an HTTPS
request can post. The URLs are kept in app_settings (WEBHOOKS_KEY).

No Streamlit here, so the agent and the console can both use it.
"""
import argparse
import datetime as _dt
import json
import re
import sys
import urllib.request

import arrival_sections as secs

WEBHOOKS_KEY = "teams_webhooks"        # {"houseperson": url, "housekeeping": url, "test": url}
SENT_KEY = "teams_notes_sent"          # {date, at, by, host, results}

HOUSEPERSON = ["Room Move", "Pack n Play", "Highchair", "Rollaway", "Special Request",
               "Dog arriving"]
HOUSEKEEPING = ["VIP", "Room Move", "Stayover", "Robes", "Celebration", "Early In",
                "Late Arrival", "Late Checkout"]
TITLE = {"VIP": "VIP Inspections", "Room Move": "Room Moves", "Stayover": "Stayovers",
         "Robes": "Robes", "Pack n Play": "Pack n Play", "Highchair": "Highchairs",
         "Rollaway": "Rollaway", "Special Request": "Special Requests",
         "Dog arriving": "Dogs Arriving", "Celebration": "Celebrations",
         "Early In": "Early Ins", "Late Arrival": "Late Arrival",
         "Late Checkout": "Late Checkouts"}

_ROOM = re.compile(r'\b([1-9]\d{3}[A-Z]{1,4})\b')
_TIME = re.compile(r'\b(\d{1,2}(?::\d{2})?\s*(?:am|pm))\b', re.I)
# Arrows of any length -- "1321A ====> 2335A" (5 Nov) was dropped when only
# "=>" was known. Kept the same as the Schedule page's _ARROW.
_ARROW = r'(?:[>→⇒➡®à]|[-=]+>|–|—|\bto\b|-+)'
_MOVE = re.compile(r'([1-9]\d{3}[A-Z]{1,4})\s*' + _ARROW + r'\s*([1-9]\d{3}[A-Z]{1,4})', re.I)
_BULLET = re.compile(r'^[\s\t]*(?:[*•◦‣⁃·\-–]+|\d+[.)])\s*')
_CELEB = re.compile(r'^(Birthday|Anniver\w*|Misc\.?|Other)$', re.I)
_EMPTY = {"", "n/a", "na", "none", "nil", "-", "--", "x"}


def expand(code):
    """'3240AB' is two doors, 3240A and 3240B -- the same rule, and the same
    check against the floor plans, as the Schedule page's expand_compound_room."""
    s = str(code).upper()
    m = re.match(r'^([1-9]\d{3})([A-Z]{2,4})$', s)
    if not m:
        return [s]
    parts = [m.group(1) + ch for ch in m.group(2)]
    try:
        import property_map as pmap
        if pmap.parse(s):
            return [s]
        if all(pmap.parse(p) for p in parts):
            return parts
    except Exception:
        pass
    return parts


def _rooms(text):
    return [r for c in _ROOM.findall(text.upper()) for r in expand(c)]


def parse(text):
    """{section: [item]} in the report's order. An item is a dict: `rooms`,
    `line` (what the desk wrote, tidied), and per section `move` (from, to),
    `time` (late checkout) or `kind` (celebration)."""
    out, section, kind, late = {}, None, None, None
    for raw in (text or "").splitlines():
        line = _BULLET.sub("", raw).strip()
        if not line:
            continue
        head, rest = (line.split(":", 1) + [""])[:2] if ":" in line else (line, "")
        key = secs.norm_heading(head)
        opened = None
        if key in secs.NOTE_SECTIONS:
            opened = secs.NOTE_SECTIONS[key]
        elif key in secs.LATE_SECTIONS:
            opened = "Late Checkout"
        elif key in secs.SKIP_SECTIONS:
            opened = ""
        elif line.endswith(":") and not _ROOM.search(line.upper()) and 0 < len(key.split()) <= 5:
            opened = ""                         # an unknown heading still closes the last one
        if opened is not None:
            section, kind, late = opened, None, None
            line = rest.strip()
            if not line:
                continue
        if not section or line.lower() in _EMPTY:
            continue
        bag = out.setdefault(section, [])
        if section == "Late Checkout":
            t = _TIME.search(line)
            if t:
                late = re.sub(r'\s+', ' ', t.group(1)).lower()
            rooms = _rooms(line)
            if rooms and late:                  # a time, or a signature: neither is a room
                bag.append({"rooms": rooms, "line": line, "time": late})
            continue
        if section == "Celebration":
            c = _CELEB.match(line)
            if c:
                k = c.group(1)
                kind = ("Anniversary" if k.lower().startswith("anniver") else
                        None if k.lower().startswith(("misc", "other")) else k.title())
                continue
        if section == "Room Move":
            for mv in _MOVE.finditer(line.upper()):
                bag.append({"rooms": [mv.group(1), mv.group(2)], "line": line,
                            "move": (mv.group(1), mv.group(2))})
            continue
        rooms = _rooms(line)
        # Whatever the desk wrote beside the room ("3140A 1pm", "2 cribs") rides along.
        extra = re.sub(r'\s+', ' ', re.sub(_ROOM.pattern, "", line, flags=re.I)).strip(" -,:;") \
            if rooms else ""
        bag.append({"rooms": rooms, "line": line, "extra": extra, "kind": kind})
    return {k: v for k, v in out.items() if v and k}


# ── who has each room today ──────────────────────────────────────────────────
def assignments(rows):
    """{room: (housekeeper, rqs)} from the day's sheet rows (hotsos_sync)."""
    out = {}
    for r in rows or []:
        for room in expand(r.get("room", "")):
            out[room] = ((r.get("hskp") or "").strip(), (r.get("rqs") or "").strip())
    return out


def _who(room, assign):
    if room not in assign:
        # A lock-off the plans know as one unit ("1222EF", 7 Nov) is on the
        # sheet door by door: 1222E with one person, 1222F with another.
        m = re.match(r'^([1-9]\d{3})([A-Z]{2,4})$', str(room))
        doors = [m.group(1) + ch for ch in m.group(2)] if m else []
        if doors and any(d in assign for d in doors):
            return "; ".join(f"{d}: {_who(d, assign)}" for d in doors)
        return "not on today's sheet"
    h, r = assign[room]
    return f"HK {h or '—'} · RQS {r or '—'}"


# ── the two messages ─────────────────────────────────────────────────────────
def _houseperson_lines(section, items):
    # Rooms only: the housepersons know where every room is.
    out = []
    for it in items:
        if it.get("move"):
            a, b = it["move"]
            out.append(f"**{a} → {b}**")
            continue
        if not it["rooms"]:
            out.append(it["line"])
            continue
        for room in it["rooms"]:
            out.append(f"**{room}**" + (f" · {it['extra']}" if it.get("extra") else ""))
    return out


def _housekeeping_lines(section, items, assign):
    out = []
    for it in items:
        if it.get("move"):
            a, b = it["move"]
            out.append(f"**{a} → {b}** — from: {_who(a, assign)}; to: {_who(b, assign)}")
            continue
        if not it["rooms"]:
            out.append(it["line"])
            continue
        for room in it["rooms"]:
            detail = it.get("time") and f"out {it['time']}" or it.get("kind") or it.get("extra") or ""
            out.append(f"**{room}**" + (f" · {detail}" if detail else "") + f" — {_who(room, assign)}")
    return out


def build(day, report_text, rows):
    """{'houseperson': message, 'housekeeping': message}. A message is
    {title, subtitle, blocks: [(heading, [lines])], empty: [headings]}."""
    parsed = parse(report_text)
    assign = assignments(rows)
    when = f"{day:%a %b} {day.day}"
    msgs = {}
    for name, order, title, sub in (
            ("houseperson", HOUSEPERSON, f"Houseperson notes · {when}",
             "From the front desk's Arrival Report"),
            ("housekeeping", HOUSEKEEPING, f"Housekeeping notes · {when}",
             "From the front desk's Arrival Report, with who has each room on today's sheet")):
        blocks, empty = [], []
        for s in order:
            items = parsed.get(s, [])
            lines = (_houseperson_lines(s, items) if name == "houseperson"
                     else _housekeeping_lines(s, items, assign))
            (blocks.append((TITLE[s], lines)) if lines else empty.append(TITLE[s]))
        msgs[name] = {"title": title, "subtitle": sub, "blocks": blocks, "empty": empty}
    return msgs


def as_text(msg):
    out = [msg["title"], msg["subtitle"], ""]
    for head, lines in msg["blocks"]:
        out.append(head)
        out += [f"  • {l.replace('**', '')}" for l in lines]
    if msg["empty"]:
        out += ["", "Nothing today: " + ", ".join(msg["empty"])]
    return "\n".join(out)


def as_card(msg):
    """An Adaptive Card (1.4, which Teams renders on desktop and phone)."""
    body = [{"type": "TextBlock", "text": msg["title"], "weight": "Bolder", "size": "Large",
             "wrap": True},
            {"type": "TextBlock", "text": msg["subtitle"], "isSubtle": True, "spacing": "None",
             "wrap": True, "size": "Small"}]
    for head, lines in msg["blocks"]:
        body.append({"type": "TextBlock", "text": head, "weight": "Bolder", "color": "Accent",
                     "spacing": "Medium", "separator": True, "wrap": True})
        body += [{"type": "TextBlock", "text": f"• {l}", "wrap": True, "spacing": "Small"}
                 for l in lines]
    if msg["empty"]:
        body.append({"type": "TextBlock", "text": "Nothing today: " + ", ".join(msg["empty"]),
                     "isSubtle": True, "size": "Small", "wrap": True, "spacing": "Medium",
                     "separator": True})
    return {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "type": "AdaptiveCard", "version": "1.4", "msteams": {"width": "Full"},
            "body": body}


def post(url, msg, timeout=30, card=None):
    """Send one message to a Teams workflow URL. Returns (HTTP status, body).
    `card` is a ready Adaptive Card, for messages that are not notes."""
    payload = {"type": "message", "attachments": [{
        "contentType": "application/vnd.microsoft.card.adaptive", "contentUrl": None,
        "content": card or as_card(msg)}]}
    req = urllib.request.Request(url, data=json.dumps(payload).encode(), method="POST",
                                 headers={"Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status, r.read().decode(errors="replace")[:300]
    except urllib.error.HTTPError as ex:
        return ex.code, ex.read().decode(errors="replace")[:300]


# ── the morning send (hotsos_agent calls run_morning) ─────────────────────────
SEND_AT = (7, 30)            # property time; the 5 AM build and auto-push are long done
GIVE_UP_HOUR = 11            # no report or no tab by then: say so, send nothing


def arrival_text(day, arr_folder=None):
    """(text, file name) of the day's Arrival Report, or ("", why).

    The office PC has the folder synced; a PC without it reads the folder from
    SharePoint, dated as SharePoint dates it, so daily_build's own pick (a
    resend beats an earlier copy) chooses the same file either way."""
    import os
    import tempfile
    from pathlib import Path
    import daily_build
    if arr_folder and Path(arr_folder).exists():
        p = daily_build.find_arrival_report(arr_folder, day)
        return (daily_build.read_arrival_report(p), p.name) if p else ("", "not in the synced folder")
    import sharepoint
    files = [(n, m) for n, m in sharepoint.list_folder("Arrival Reports", top=15)
             if "arriv" in n.lower()]
    if not files:
        return "", "Arrival Reports folder not readable from SharePoint"
    tmp = Path(tempfile.mkdtemp(prefix="arrivals_"))
    for name, modified in files:
        data, _ = sharepoint.fetch(f"Arrival Reports/{name}")
        if data is None:
            continue
        (tmp / name).write_bytes(data)
        t = _dt.datetime.fromisoformat(modified.replace("Z", "+00:00")).timestamp()
        os.utime(tmp / name, (t, t))
    p = daily_build.find_arrival_report(tmp, day)
    return (daily_build.read_arrival_report(p), p.name) if p else ("", "no report for the day yet")


def run_morning(day, read_day, arr_folder=None, test=False, already=None, log=print):
    """Build both messages and post whichever has not gone yet. Returns the
    record kept under SENT_KEY. `read_day(day)` -> (tab, rows), live sheet."""
    import db
    hooks = db._load_key(WEBHOOKS_KEY) or {}
    rec = {"date": str(day), "test": test, "results": dict((already or {}).get("results") or {})}
    text, src = arrival_text(day, arr_folder)
    if not text:
        return dict(rec, status="waiting", why=f"Arrival Report: {src}")
    rec["report"] = src
    try:
        tab, rows = read_day(day)
    except LookupError as ex:
        return dict(rec, status="waiting", why=f"sheet: {ex}")
    rec["tab"] = tab
    msgs = build(day, text, rows)
    for name, group in (("houseperson", "GC8 AM Houseperson 7am -3pm"),
                        ("housekeeping", "GC8 - Housekeeping")):
        if str(rec["results"].get(name, "")).startswith("2"):
            continue                                    # went on an earlier pass
        url = hooks.get("test" if test else name)
        if not url:
            rec["results"][name] = "no workflow URL"
            continue
        m = msgs[name]
        if test:
            m = dict(m, title=f"TEST for {group} · {m['title']}")
        st, body = post(url, m)
        rec["results"][name] = f"{st}" if 200 <= st < 300 else f"{st} {body[:120]}"
        log(f"teams notes -> {group}{' (test)' if test else ''}: HTTP {st}")
    ok = all(str(rec["results"].get(n, "")).startswith("2") for n in ("houseperson", "housekeeping"))
    return dict(rec, status="sent" if ok else "failed")


# ── 9 PM: tomorrow's charts, to Hari's own chat (HP, 4 Nov) ───────────────────
# A preview built the night before from the forecast's room list, so the
# evening can be planned: who has what, who is spare, what is still open.
# Sent to the "personal" webhook, else "test" -- both post to Hari alone.
PREVIEW_KEY = "evening_preview_sent"     # {date, at, status, results}
PREVIEW_AT = (21, 0)
PREVIEW_UNTIL_HOUR = 23

_SVC_SHORT = {"Full Clean": "FC", "Full Clean (IH)": "IH", "Daily Service": "DS",
              "Dust n Vac": "DV"}


def why_held(g, r):
    """Why the schedule kept a room off every chart, in two or three words --
    the same tests the Schedule page uses to set it aside."""
    text = " ".join(str(r.get(k) or "") for k in ("notes", "service", "status")).lower()
    guest = re.sub(r"\s+", " ", str(r.get("guest") or "")).strip().lower()
    if "stayover" in text or "stay over" in text:
        return "stayover"
    if "p/u model" in text or "pu model" in text:
        return "P/U model"
    if guest.startswith("buyback"):
        return "buyback — may be clean"
    if g.get("unalloc_group") or guest in ("unallocated", "---", ""):
        return "unallocated — may be clean"
    if guest in ("room, walk", "deposit, deposit"):
        return "no guest yet"
    return "to confirm"


def preview_card(day, groups, extra, title=None, note=None):
    """The Adaptive Card: one row per chart -- housekeeper, rooms, minutes,
    RQS -- then everything a manager would want to know the night before.
    `extra` is {title: [lines]} in display order; empty ones are left out.
    `title` and `note` replace the evening's own heading and its sentence
    about the forecast (the 8 AM Daily Report uses the same card for the
    day's final charts)."""
    def mins(g):
        return sum(r.get("time", 0) or 0 for r in g.get("rooms") or [])

    def row(cells, bold=False, sep=False):
        widths = (30, 44, 11, 22)
        return {"type": "ColumnSet", "spacing": "Small", "separator": sep, "columns": [
            {"type": "Column", "width": w, "items": [
                {"type": "TextBlock", "text": t, "wrap": True, "size": "Small",
                 "weight": "Bolder" if bold else "Default"}]}
            for t, w in zip(cells, widths)]}

    order = {"Full Clean": 0, "Full Clean (IH)": 1, "Daily Service": 2, "Dust n Vac": 3}
    # Each RQS's round together, its charts in walking order (FC-A, FC-B ...,
    # FC-AA after FC-Z). Sorting on the housekeeper's name scattered every
    # round down the card (HP, 7 Nov).
    real = sorted((g for g in groups if g.get("rooms") and not g.get("verify_group")),
                  key=lambda g: (order.get(g.get("service_type"), 9),
                                 str(g.get("inspector") or "~"),
                                 len(str(g.get("label", ""))), str(g.get("label", ""))))
    checks = [g for g in groups if g.get("verify_group") and g.get("rooms")]
    n_rooms = sum(len(g.get("rooms") or []) for g in real)
    people = {g.get("housekeeper") for g in real if g.get("housekeeper")
              and not str(g.get("housekeeper")).startswith(("Need", "No HK"))}
    rqs = {g.get("inspector") for g in real if g.get("inspector")
           and not str(g.get("inspector")).startswith("Inspector ")}
    note = note if note is not None else ("Built tonight from the forecast's room list; the 5 AM "
                                          "build uses the morning's and may differ.")
    body = [{"type": "TextBlock", "size": "Large", "weight": "Bolder", "wrap": True,
             "text": title or f"Tomorrow · {day:%a %b} {day.day} — preview"},
            {"type": "TextBlock", "isSubtle": True, "size": "Small", "spacing": "None", "wrap": True,
             "text": f"{n_rooms} rooms on charts · {len(people)} housekeepers · {len(rqs)} RQS. {note}"},
            row(["Housekeeper", "Rooms", "Min", "RQS"], bold=True, sep=True)]
    prev = None
    for g in real:
        hk = str(g.get("housekeeper") or "")
        if not hk or hk.startswith(("Need", "No HK")):
            hk = "⚠ nobody" if not g.get("dv_rqs2") else "RQS 2 round"
        rooms = ", ".join(str(r.get("room", "")) for r in g.get("rooms") or [])
        here = (g.get("service_type"), g.get("inspector"))
        tag = g.get("label") or _SVC_SHORT.get(g.get("service_type"), "")
        body.append(row([hk, f"{tag} · {rooms}",
                         str(mins(g)) if mins(g) else "—", str(g.get("inspector") or "—")],
                        sep=prev is not None and here != prev))
        prev = here
    if checks:
        extra = dict(extra)
        extra.setdefault("Not on a chart", []).append(
            f"{sum(len(g['rooms']) for g in checks)} rooms held back to check or confirm "
            f"({sum(mins(g) for g in checks)} min): "
            + ", ".join(f"{r.get('room', '')} ({why_held(g, r)})" for g in checks for r in g["rooms"]))
    for title, lines in extra.items():
        if not lines:
            continue
        body.append({"type": "TextBlock", "text": title, "weight": "Bolder", "color": "Accent",
                     "spacing": "Medium", "separator": True, "wrap": True})
        body += [{"type": "TextBlock", "text": f"• {l}", "wrap": True, "spacing": "Small",
                  "size": "Small"} for l in lines]
    return {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
            "type": "AdaptiveCard", "version": "1.4", "msteams": {"width": "Full"},
            "body": body}


def main():
    ap = argparse.ArgumentParser(description="Arrival Report notes for Teams")
    ap.add_argument("report", help="the Arrival Report (.txt or .htm)")
    ap.add_argument("--sheet", help="GC8 workbook (.xlsx) for who has each room")
    ap.add_argument("--date", default=None)
    ap.add_argument("--send", metavar="URL", help="post both messages to this workflow URL")
    a = ap.parse_args()
    import clock
    import daily_build
    day = _dt.date.fromisoformat(a.date) if a.date else clock.today()
    rows = []
    if a.sheet:
        import hotsos_sync as hs
        rows = hs.read_workbook(a.sheet, day)[1]
    msgs = build(day, daily_build.read_arrival_report(a.report), rows)
    sys.stdout.reconfigure(encoding="utf-8")
    for name, m in msgs.items():
        print(f"===== {name}\n{as_text(m)}\n")
        if a.send:
            print("  sent:", post(a.send, m))


if __name__ == "__main__":
    main()


# ── the chats' addresses, kept so a new account can take over fast ───────────
# Hari, 25 Nov: "in case the id changes, we should be able to be up asap from
# the new id". Each chat's workflow belongs to whoever made it; if that
# account goes, the workflow stops and somebody makes a new one from the same
# Teams template (RECREATE) and pastes its address on the Admin page, which
# lands here. The last few addresses are kept, so a wrong paste can be undone.
CHATS = {
    "houseperson": ("GC8 AM Houseperson 7am -3pm", "the morning carry-up notes"),
    "housekeeping": ("GC8 - Housekeeping", "the morning housekeeping notes, each room with its HK and RQS"),
    "test": ("the test chat", "test cards, the agent's alerts and the GitHub watchdog"),
    "daily_report": ("Daily Report 📊", "the day's final charts at 8 AM and how the day ran at 4:15 PM"),
}
HISTORY_KEEP = 3
RECREATE = [
    "In Teams, open the chat (e.g. “GC8 - Housekeeping”) signed in as the new account.",
    "Chat menu (…) → **Workflows** → search **“Send webhook alerts to a chat”** → choose it.",
    "Name it as before (e.g. “BGV Teams notes - GC8 Housekeeping”), sign in when asked, "
    "pick that same chat, **Save**.",
    "Copy the address it shows (starts with https://…) and paste it below for that chat.",
    "Tick “Send a test card” for the test chat to check it; the team chats get the next "
    "morning's notes at 7:30.",
]


def mask(url) -> str:
    """Enough of an address to tell two apart, never the whole of it (it
    works as a password: anyone with it can post to the chat)."""
    u = str(url or "")
    if not u:
        return "not set"
    host = u.split("/")[2] if u.count("/") >= 2 else u[:20]
    return f"{host[:28]}… …{u[-6:]}"


def valid_url(url):
    """None if it looks like a Teams/Power Automate workflow address, else why not."""
    u = str(url or "").strip()
    if not u.startswith("https://"):
        return "it should start with https://"
    host = (u.split("/")[2].lower() if u.count("/") >= 2 else "").split(":")[0]
    if not any(host.endswith(h) for h in ("powerplatform.com", "logic.azure.com",
                                           "powerautomate.com", "office.com")):
        return f"that isn't a Power Automate / Teams workflow address ({host or 'no host'})"
    if " " in u or len(u) < 60:
        return "the address looks cut short -- copy it again in full"
    return None


def set_webhook(chat, url, by, flow_name=""):
    """Store a chat's new address; the one it replaces goes into its history."""
    if chat not in CHATS:
        raise ValueError(f"unknown chat {chat!r}")
    why = valid_url(url)
    if why:
        raise ValueError(why)
    import clock
    import db
    rec = db._load_key(WEBHOOKS_KEY) or {}
    old = rec.get(chat)
    hist = dict(rec.get("history") or {})
    if old and old != url.strip():
        hist[chat] = ([{"url": old, "until": clock.stamp(),
                        "by": (rec.get("by_chat") or {}).get(chat) or rec.get("set_by")}]
                      + list(hist.get(chat) or []))[:HISTORY_KEEP]
    rec[chat] = url.strip()
    rec["history"] = hist
    rec.setdefault("by_chat", {})[chat] = by
    rec.setdefault("at_chat", {})[chat] = clock.stamp()
    if flow_name:
        rec.setdefault("flows", {})[chat] = flow_name
    db._upsert_key(WEBHOOKS_KEY, rec)
    return rec


def undo_webhook(chat, by):
    """Put back the address this chat had before the last change."""
    import db
    rec = db._load_key(WEBHOOKS_KEY) or {}
    hist = list((rec.get("history") or {}).get(chat) or [])
    if not hist:
        raise ValueError("no earlier address kept for this chat")
    prev = hist.pop(0)
    rec[chat] = prev["url"]
    rec["history"][chat] = hist
    rec.setdefault("by_chat", {})[chat] = f"{by} (undo)"
    import clock
    rec.setdefault("at_chat", {})[chat] = clock.stamp()
    db._upsert_key(WEBHOOKS_KEY, rec)


def send_test(chat, by):
    """A small card to the chat, to prove the address works. (HTTP status, body)."""
    import db
    url = (db._load_key(WEBHOOKS_KEY) or {}).get(chat)
    if not url:
        return 0, "no address set"
    name = CHATS.get(chat, (chat, ""))[0]
    card = {"$schema": "http://adaptivecards.io/schemas/adaptive-card.json", "type": "AdaptiveCard",
            "version": "1.4", "body": [
                {"type": "TextBlock", "text": "✅ GC8 Housekeeping app connected", "weight": "Bolder",
                 "size": "Medium", "wrap": True},
                {"type": "TextBlock", "wrap": True, "isSubtle": True,
                 "text": f"This chat ({name}) will get {CHATS.get(chat, ('', 'the app'))[1]}. "
                         f"Test sent by {by}."}]}
    return post(url, None, card=card)
