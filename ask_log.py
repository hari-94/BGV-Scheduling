"""
ask_log.py -- questions about GC8 Inspections, answered from the Report's own
numbers (Hari, 5 Dec).

A manager types "who cleaned 2307B on Nov 14" or "how many rooms did Carmen
inspect in November" on the Ask page. It answers in a sentence, lists what it
counted, and names the sheet tab each row came from. No Streamlit here, so it is
testable alone.

A question becomes an answer in three steps, and only the first may use a model:

  1. plan    The question becomes a Plan: what is asked, the room, the person as
             typed, the dates, the job. `plan_rules` does it with patterns and is
             always there. `plan_claude` asks Claude for the same Plan as a
             structured output when the app has a key. Claude is sent the question
             and today's date, nothing else: not the sheet, not the staff list. A
             failed or refused call falls back to the rules.
  2. person  The name as typed is matched to the people the Report counts
             (`resolve`). When two people fit ("Luis"), the page asks which one;
             it never guesses.
  3. answer  Counted from report_data.build's result, the one the Report page
             draws, through report_data.tally: a number here is the Report's
             number, not a second count that could disagree. Rooms and cells come
             from the synced days, so every answer can show the tab and the cell
             as the team typed it.
"""
import dataclasses
import datetime as _dt
import difflib
import os
import re
import unicodedata

import report_data as rd

VERSION = 2
CLAUDE_MODEL = os.environ.get("ASK_LOG_MODEL", "claude-opus-5-5")

INTENTS = ("who", "room", "count", "top", "day", "help")
JOBS = {"fc": "Full Clean", "ds": "Daily Service", "dv": "Dust n Vac"}
# report_data.build's lists for a person and a day: what each one is.
CLEANED = {"fc": "Full Clean", "ds": "Daily Service", "dvc": "Dust n Vac"}
INSPECTED = {"in": "Full Clean", "dv": "Dust n Vac"}
_ROOM = re.compile(r"\b([1-9]\d{3}[a-i])\b", re.I)


@dataclasses.dataclass
class Plan:
    intent: str = "help"      # who | room | count | top | day | help
    room: str = ""
    person: str = ""          # as typed in the question
    role: str = ""            # "rqs" inspecting, "hk" cleaning, "" either
    job: str = ""             # "fc" | "ds" | "dv" | ""
    start: str = ""           # ISO, inclusive; "" = not said
    end: str = ""
    top: int = 0
    fewest: bool = False
    by: str = "rules"         # who made the plan: "rules" or "claude"


@dataclasses.dataclass
class Answer:
    text: str
    rows: list = dataclasses.field(default_factory=list)      # a table, one dict a row
    cites: list = dataclasses.field(default_factory=list)     # "Nov 14 · 2307B"
    choices: list = dataclasses.field(default_factory=list)   # people to pick from
    facts: dict = dataclasses.field(default_factory=dict)     # the answer as data, for tests
    plan: Plan = None
    note: str = ""


# ── words ────────────────────────────────────────────────────────────────────
def _ascii(s) -> str:
    return unicodedata.normalize("NFKD", str(s or "")).encode("ascii", "ignore").decode()


def _words(s) -> list:
    return re.findall(r"[a-z0-9]+", _ascii(s).lower().replace(".", " "))


def _osa(a, b) -> int:
    """Edit distance with a swap of two neighbours as one edit ("Roza", "Rsoa")."""
    d = [[i + j if i * j == 0 else 0 for j in range(len(b) + 1)] for i in range(len(a) + 1)]
    for i in range(1, len(a) + 1):
        for j in range(1, len(b) + 1):
            d[i][j] = min(d[i - 1][j] + 1, d[i][j - 1] + 1, d[i - 1][j - 1] + (a[i - 1] != b[j - 1]))
            if i > 1 and j > 1 and a[i - 1] == b[j - 2] and a[i - 2] == b[j - 1]:
                d[i][j] = min(d[i][j], d[i - 2][j - 2] + 1)
    return d[-1][-1]


def _near(typed, real) -> bool:
    return typed == real or (len(typed) >= 4 and len(real) >= 4 and _osa(typed, real) <= 1)


def resolve(typed, names) -> list:
    """The people `typed` fits, best fit first; [] for nobody.

    A first name alone, a surname alone, a first name and an initial or a
    surname, one typo in either. Several people at the same best fit are all
    returned: the page asks which one rather than picking."""
    t = _words(typed)
    if not t:
        return []
    scored = []
    for n in names:
        w = _words(n)
        if not w:
            continue
        first, last = w[0], (w[-1] if len(w) > 1 else "")
        if len(t) == 1:
            x = t[0]
            s = 3 if x in (first, last) else 2 if _near(x, first) or (last and _near(x, last)) else 0
        else:
            a, b = t[0], t[-1]
            fa = _near(a, first) or (len(a) == 1 and first.startswith(a))
            lb = bool(last) and (_near(b, last) or (len(b) <= 2 and last.startswith(b)))
            s = (4 if (a, b) == (first, last) else 3) if fa and lb else 0
        if s:
            scored.append((s, n))
    if not scored:
        return []
    best = max(s for s, _ in scored)
    return sorted(n for s, n in scored if s == best)


def closest(typed, names, n=3) -> list:
    pool = {_ascii(x).lower(): x for x in names}
    for x in names:
        pool.setdefault(_words(x)[0], x)
    hits = difflib.get_close_matches(_ascii(typed).lower(), list(pool), n=n * 2, cutoff=0.6)
    out = []
    for h in hits:
        if pool[h] not in out:
            out.append(pool[h])
    return out[:n]


# ── dates ────────────────────────────────────────────────────────────────────
_MONTHS = {m.lower(): i for i, m in enumerate(
    ("jan feb mar apr may jun jul aug sep oct nov dec").split(), 1)}
_MONTHS.update({_dt.date(2000, i, 1).strftime("%B").lower(): i for i in range(1, 13)})
_MONTHS["sept"] = 9
_MON = "|".join(sorted(_MONTHS, key=len, reverse=True))


def _year_for(month, day, today):
    """The sheet only holds days gone by: a date that would fall more than a
    week after today is last year's."""
    for y in (today.year, today.year - 1):
        try:
            d = _dt.date(y, month, day)
        except ValueError:
            return None
        if d <= today + _dt.timedelta(days=7):
            return d
    return None


def find_dates(q, today) -> list:
    """Every date the question names, in order: ISO, 11/14, Nov 14, 14 Nov,
    today, yesterday."""
    s = _ascii(q).lower()
    found = []
    for m in re.finditer(r"\b(20\d\d)-(\d{1,2})-(\d{1,2})\b", s):
        try:
            found.append((m.start(), _dt.date(int(m[1]), int(m[2]), int(m[3]))))
        except ValueError:
            pass
    for m in re.finditer(r"(?<![\d-])(\d{1,2})/(\d{1,2})(?:/(\d{2,4}))?(?![\d/])", s):
        mo, dy = int(m[1]), int(m[2])
        if m[3]:
            y = int(m[3]) + (2000 if len(m[3]) == 2 else 0)
            try:
                found.append((m.start(), _dt.date(y, mo, dy)))
            except ValueError:
                pass
        elif 1 <= mo <= 12:
            d = _year_for(mo, dy, today)
            if d:
                found.append((m.start(), d))
    for m in re.finditer(rf"\b({_MON})\.?\s+(\d{{1,2}})(?:st|nd|rd|th)?\b(?!\s*(?:am|pm|:))", s):
        d = _year_for(_MONTHS[m[1]], int(m[2]), today)
        if d:
            found.append((m.start(), d))
    for m in re.finditer(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?\s+(?:of\s+)?({_MON})\b", s):
        d = _year_for(_MONTHS[m[2]], int(m[1]), today)
        if d:
            found.append((m.start(), d))
    for m in re.finditer(r"\b(today|yesterday)\b", s):
        found.append((m.start(), today if m[1] == "today" else today - _dt.timedelta(days=1)))
    found.sort()
    out = []
    for _, d in found:
        if d not in out:
            out.append(d)
    return out


def find_period(q, today):
    """(start, end) for a period the question names without two dates: this or
    last week / month / year, the last N days, a month by name, since a date."""
    s = _ascii(q).lower()
    monday = today - _dt.timedelta(days=today.weekday())
    if re.search(r"\bthis week\b", s):
        return monday, today
    if re.search(r"\blast week\b", s):
        return monday - _dt.timedelta(days=7), monday - _dt.timedelta(days=1)
    m = re.search(r"\b(?:last|past)\s+(\d{1,3})\s+days?\b", s)
    if m:
        return today - _dt.timedelta(days=int(m[1]) - 1), today
    first = today.replace(day=1)
    if re.search(r"\bthis month\b|\bmonth to date\b", s):
        return first, today
    if re.search(r"\blast month\b", s):
        end = first - _dt.timedelta(days=1)
        return end.replace(day=1), end
    if re.search(r"\bthis year\b|\bytd\b|\byear to date\b", s):
        return today.replace(month=1, day=1), today
    m = re.search(rf"\b(?:in|for|during|of|over|across|whole|all of)\s+({_MON})\b(?:\s+(20\d\d))?(?!\s+\d)", s) \
        or re.search(rf"^\s*({_MON})\b(?:\s+(20\d\d))?(?!\s+\d)|\b({_MON})(?:\s+(20\d\d))?\s*\??\s*$", s)
    if m:
        name = next(g for g in m.groups()[::2] if g)
        year = next((g for g in m.groups()[1::2] if g), None)
        mo = _MONTHS[name]
        y = int(year) if year else (today.year if mo <= today.month else today.year - 1)
        start = _dt.date(y, mo, 1)
        end = (_dt.date(y + (mo == 12), mo % 12 + 1, 1) - _dt.timedelta(days=1))
        return start, min(end, today)
    m = re.search(r"\bsince\b", s)
    if m:
        ds = find_dates(s[m.end():], today)
        if ds:
            return ds[0], today
    return None


# ── step 1: the plan, by rules ───────────────────────────────────────────────
# Words that are never part of a person's name in a question.
_NOT_NAME = set("""
a about after all also am an and any are as at be been before between both but by can could
count day days did do does done during each every for from had has have how i in inspect inspected
inspecting inspection inspections inspector inspectors is it its just last list log many me month
months most much my number of on or our over past please rank ranked ranking rooms room rqs show
since so tell than that the their them there these this those through time times to today top total
unit units was we week weeks were what when where which who whom whose why will with year years
yesterday you clean cleaned cleaning cleans cleaner housekeeper housekeepers housekeeping hk hsk
hskp full daily service services dust vac dnv deep job jobs checkout checkouts stayover stayovers
check out departures departure history ever least fewest best leaderboard leader leaders give get
find did does had worked work working day's per average than he she they who's whos room's
everyone everybody anyone anybody people person staff team
""".split()) | set(_MONTHS) | {"st", "nd", "rd", "th"}

_RX = {
    "top": re.compile(r"\b(top\s*\d*|the most|most\b|fewest|least|rank\w*|leader\w*|best)\b"),
    "count": re.compile(r"\b(how many|number of|count|total|tally|how much)\b"),
    "history": re.compile(r"\b(history|log|every time|all (?:the )?(?:visits|times|days)|when was|"
                          r"last (?:cleaned|inspected|done)|timeline|times)\b"),
    "day": re.compile(r"\b(which|what) rooms\b|\brooms did\b|\bwhat did\b|\bwhere was\b|\brooms (?:for|of)\b"),
    "rqs": re.compile(r"\binspect\w*|\brqs\b|\bchecked\b|\bsigned off\b|\binspector"),
    "hk": re.compile(r"\bclean\w*|\bhousekeep\w*|\bhk\b|\bhskp\b"),
    "fc": re.compile(r"\bfull ?cleans?\b|\bfc\b|\bcheck ?outs?\b|\bdepartures?\b|\bdeep cleans?\b"),
    "ds": re.compile(r"\bdaily(?: service)?s?\b|\bds\b|\bstay ?overs?\b"),
    "dv": re.compile(r"\bdust\w*\s*(?:n|and|&|'n')?\s*vac\w*|\bdnv\b|\bd&v\b|\bdust\b"),
}


def _person_text(q) -> str:
    """What is left of the question once rooms, dates and question words are
    taken out -- the name, as typed."""
    s = _ROOM.sub(" ", _ascii(q))
    s = re.sub(r"\b20\d\d-\d{1,2}-\d{1,2}\b|\b\d{1,2}/\d{1,2}(?:/\d{2,4})?\b", " ", s)
    for job in ("dv", "fc", "ds"):                 # "Dust n Vac" would leave its "n" behind
        s = re.sub(_RX[job].pattern, " ", s, flags=re.I)
    words = [re.sub(r"'s$", "", w) for w in re.findall(r"[A-Za-z][A-Za-z.'-]*", s)]   # "Lucia's" -> "Lucia"
    keep = [w for w in words if w.lower().strip(".'") not in _NOT_NAME]
    return " ".join(keep).strip(" .")


def resolve_loose(typed, names) -> list:
    """resolve(), and failing that the longest run of the typed words that fits
    someone: "teresa finish" is Teresa, whatever "finish" was doing there."""
    fits = resolve(typed, names)
    w = typed.split()
    for size in range(len(w) - 1, 0, -1):
        if fits:
            break
        for i in range(len(w) - size + 1):
            fits = resolve(" ".join(w[i:i + size]), names)
            if fits:
                break
    return fits


# What the sheet can't answer: guests, pay, logins, the future.
_OFF_TOPIC = re.compile(r"\b(guests?|phone|e-?mail|address|pay|paid|salary|wages?|tips?|password|"
                        r"tomorrow|next (?:week|month)|forecast|will|going to)\b")


def plan_rules(q, today) -> Plan:
    s = _ascii(q).lower()
    p = Plan()
    if _OFF_TOPIC.search(s):
        return p
    m = _ROOM.search(s)
    p.room = m[1].upper() if m else ""
    if not p.room and re.search(r"\b(?:room|unit|apt|apartment)\s+#?\d", s):
        p.intent = "who"                           # "room 9999Z": a room, but not one of ours
        return p
    dates = find_dates(q, today)
    period = find_period(q, today)
    p.person = _person_text(q)
    inspect, clean = bool(_RX["rqs"].search(s)), bool(_RX["hk"].search(s))
    p.role = "rqs" if inspect and not clean else "hk" if clean and not inspect else ""
    for job in ("fc", "dv", "ds"):                 # dust before daily: "daily dust" is rare, "dust" is not
        if _RX[job].search(s):
            p.job = job
            break
    if len(dates) >= 2 and re.search(r"\b(between|from|to|through|thru|until)\b|-", s):
        p.start, p.end = dates[0].isoformat(), dates[-1].isoformat()
    elif dates:
        p.start = p.end = dates[0].isoformat()
    if period and not (p.start and p.start != p.end):
        if not dates or re.search(r"\bsince\b", s):
            p.start, p.end = period[0].isoformat(), period[1].isoformat()

    if _RX["top"].search(s) and not p.room and not (p.person and not re.search(r"\bwho\b", s)):
        p.intent = "top"
        m = re.search(r"\btop\s*(\d{1,2})\b", s)
        p.top = int(m[1]) if m else 5
        p.fewest = bool(re.search(r"\b(fewest|least)\b", s))
        p.person = ""
    elif _RX["count"].search(s) and not p.room:
        p.intent = "count"
    elif p.room and (_RX["history"].search(s) or (p.start != p.end)):
        p.intent = "room"
    elif p.room:
        p.intent = "who"
    elif p.person and p.start and p.start == p.end:
        p.intent = "day"
    elif p.person and (p.role or p.job or p.start):
        p.intent = "count"                         # "Rosa last week"; not "the weather in town"
    return p


# ── step 1: the plan, by Claude ──────────────────────────────────────────────
# Kept word for word between calls so the prefix stays the same.
_SYSTEM = """You turn a manager's question about a hotel housekeeping inspection log into a query plan. You never answer the question yourself: code runs your plan against the log and writes the answer.

The log has one row per room per day: the room, the job (Full Clean, Daily Service, Dust n Vac, Deep Clean), the housekeeper or housekeepers who cleaned it, and the RQS (room quality supervisor) who inspected it.

intent:
- who: who cleaned and/or inspected one room, on one day or the latest day ("who did 2307B on Nov 14", "who inspected 1204A yesterday").
- room: one room's history over a period ("history of 3110C in October", "when was 2203B last cleaned").
- count: how many rooms one person cleaned or inspected over a period.
- top: people ranked by rooms cleaned or inspected over a period ("top 5 inspectors last week", "who cleaned the most Daily Service rooms in November").
- day: which rooms one person had on one day.
- help: anything the log cannot answer (guests, pay, schedules, opinions, the future) or anything that is not a question about the log.

Fields. Use "" for a text field, "any" for role or job, and 0 or false when the question does not say:
- room: the room code, upper case: four digits and a letter, like 2307B.
- person: the person's name exactly as the question writes it ("Pat Q.", "robin"). Never expand, correct or complete it.
- role: "rqs" for inspecting, "hk" for cleaning.
- job: "fc" Full Clean (also deep clean, checkout, departure), "ds" Daily Service (stayover service), "dv" Dust n Vac.
- start, end: dates as YYYY-MM-DD, inclusive, resolved against today's date given with the question. "last week" is the Monday-to-Sunday week before the current one. One day: start and end are the same. No date or period: both "".
- top: how many people a ranking lists.
- fewest: true when a ranking asks for the fewest rooms rather than the most."""


def _claude_plan_model():
    """The Plan Claude fills in, as a Pydantic model for structured output.
    Built on first use, so the module imports without pydantic installed."""
    from typing import Literal
    from pydantic import BaseModel

    class ClaudePlan(BaseModel):
        intent: Literal["who", "room", "count", "top", "day", "help"]
        room: str
        person: str
        role: Literal["rqs", "hk", "any"]
        job: Literal["fc", "ds", "dv", "any"]
        start: str
        end: str
        top: int
        fewest: bool

    return ClaudePlan


def _iso_or_blank(s) -> str:
    try:
        return _dt.date.fromisoformat(str(s).strip()).isoformat()
    except ValueError:
        return ""


def plan_claude(q, today, first="", last="", client=None):
    """(Plan, note). Plan is None when Claude could not be used -- no key, the
    call failed or was refused -- and the note says why, for the page."""
    try:
        import anthropic
    except ImportError:
        return None, "the anthropic package is not installed"
    try:
        client = client or anthropic.Anthropic()
        resp = client.beta.messages.parse(
            model=CLAUDE_MODEL,
            max_tokens=4000,
            system=_SYSTEM,
            messages=[{"role": "user", "content":
                       f"Today is {today.isoformat()}. The log covers {first or 'unknown'} to {last or 'unknown'}.\n\n"
                       f"Question: {q}"}],
            output_format=_claude_plan_model(),
            output_config={"effort": "low"},     # a parse, not a puzzle
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",                 # a declined request is re-run on a fallback model
        )
    except anthropic.AuthenticationError:
        return None, "the Claude key was refused"
    except anthropic.RateLimitError:
        return None, "Claude is busy (rate limit)"
    except anthropic.APIConnectionError:
        return None, "Claude could not be reached"
    except anthropic.APIStatusError as ex:
        return None, f"Claude answered {ex.status_code}"
    except anthropic.AnthropicError as ex:      # no key configured, and the like
        return None, f"Claude is not set up ({type(ex).__name__})"
    except ValueError:                          # a reply that isn't the plan's JSON (pydantic, json)
        return None, "Claude's plan could not be read"
    if resp.stop_reason == "refusal" or resp.parsed_output is None:
        return None, "Claude declined the question"
    c = resp.parsed_output
    p = Plan(intent=c.intent if c.intent in INTENTS else "help", room=c.room.strip().upper(),
             person=c.person.strip(), role="" if c.role == "any" else c.role,
             job="" if c.job == "any" else c.job, start=_iso_or_blank(c.start), end=_iso_or_blank(c.end),
             top=max(0, min(int(c.top or 0), 50)), fewest=bool(c.fewest), by="claude")
    if p.room and not re.fullmatch(r"[1-9]\d{3}[A-I]", p.room):
        p.room = ""
    if p.start and not p.end:
        p.end = p.start
    return p, ""


def plan(q, today, first="", last="", use_claude=False, client=None):
    """(Plan, note): Claude's when asked for and it worked, else the rules'."""
    if use_claude:
        p, why = plan_claude(q, today, first, last, client)
        if p:
            return p, ""
        return plan_rules(q, today), f"Read by rules: {why}."
    return plan_rules(q, today), ""


# ── step 3: the answer ───────────────────────────────────────────────────────
def _d(iso) -> str:
    d = _dt.date.fromisoformat(iso)
    return f"{d:%b} {d.day}"


class Log:
    """The synced sheet and the Report's count of it, indexed for questions.

    `res` is report_data.build's result as the Report page keeps it (with
    first, last and tabs added); `days` is report_data.load_days(db)."""

    def __init__(self, res, days):
        self.res, self.days = res or {}, days or {}
        self.first = self.res.get("first") or (min(self.days) if self.days else "")
        self.last = self.res.get("last") or (max(self.days) if self.days else "")
        self.people = {p: i for p, i in (self.res.get("people") or {}).items()
                       if i.get("role") in ("rqs", "hk")}
        self.names = sorted(self.people)
        # (iso, room) -> [(person, list key)]: who the Report credited, both ways.
        self.credit = {}
        for p, by_day in (self.res.get("days") or {}).items():
            for iso, slot in by_day.items():
                for key in list(CLEANED) + list(INSPECTED):
                    for room in slot.get(key, ()):
                        self.credit.setdefault((iso, room), []).append((p, key))
        self.room_days = {}
        for iso in sorted(self.days):
            for row in self.days[iso].get("rows", ()):
                self.room_days.setdefault(row[0], []).append(iso)

    def tab(self, iso) -> str:
        return (self.days.get(iso) or {}).get("tab") or _d(iso)

    def clamp(self, start, end):
        """The asked period cut to the synced days, and a note if it was cut."""
        s, e = start or self.first, end or self.last
        note = ""
        if s < self.first or e > self.last:
            note = f"The synced tabs run {_d(self.first)} to {_d(self.last)}."
        return max(s, self.first), min(e, self.last), note


def _span(s, e) -> str:
    return f"on {_d(s)}" if s == e else f"from {_d(s)} to {_d(e)}"


def _none_synced(log, p, facts) -> Answer:
    """A period wholly outside the synced tabs ("yesterday", before the 4 PM sync)."""
    asked = _span(p.start or log.first, p.end or p.start or log.last)
    return Answer(f"No tab is synced {asked}. The synced tabs run {_d(log.first)} to {_d(log.last)}.",
                  facts=facts)


def _sheet_row(log, iso, room):
    return [r for r in (log.days.get(iso) or {}).get("rows", ()) if r[0] == room]


def answer_who(log, p) -> Answer:
    iso = p.start
    seen = log.room_days.get(p.room, [])
    if not seen:
        return Answer(f"{p.room} isn't on any synced tab ({_d(log.first)} to {_d(log.last)}).")
    latest = False
    if not iso:
        iso, latest = seen[-1], True
    if iso not in log.days:
        return Answer(f"No tab is synced for {_d(iso)}. The synced tabs run {_d(log.first)} to {_d(log.last)}.")
    rows = _sheet_row(log, iso, p.room)
    if not rows:
        before = [d for d in seen if d < iso][-1:]
        after = [d for d in seen if d > iso][:1]
        near = " and ".join(_d(d) for d in before + after)
        return Answer(f"{p.room} isn't on the {log.tab(iso)} tab. Nearest days it is: {near}.",
                      cites=[f"{log.tab(d)} · {p.room}" for d in before + after])
    credit = log.credit.get((iso, p.room), [])
    lines, table = [], []
    for row in rows:
        room, fam, hskp, rqs_cell = row[:4]
        held = row[4] if len(row) > 4 else ""
        job = {"FC": "Full Clean", "DC": "Deep Clean", "DS": "Daily Service", "DV": "Dust n Vac"}.get(fam, fam or "—")
        cleaners = [x for x, k in credit if k in CLEANED]
        inspectors = [x for x, k in credit if k in INSPECTED]
        bits = []
        if p.role != "rqs":
            bits.append("cleaned by " + (", ".join(f"**{x}**" for x in cleaners) if cleaners
                                         else (f'"{hskp}" (not a housekeeper the Report counts)' if hskp else "nobody on the sheet")))
        if p.role != "hk":
            if held:
                bits.append(f"not counted as an inspection ({held})")
            else:
                bits.append("inspected by " + (", ".join(f"**{x}**" for x in inspectors) if inspectors
                                               else (f'"{rqs_cell}" (not an RQS the Report counts)' if rqs_cell else "nobody on the sheet")))
        lines.append(f"**{room}** on {_d(iso)} ({job}): " + "; ".join(bits) + ".")
        facts = {"date": iso, "cleaned_by": sorted(cleaners), "inspected_by": sorted(inspectors)}
        table.append({"Date": _d(iso), "Tab": log.tab(iso), "Room": room, "Job": job,
                      "HSKP cell": hskp, "RQS cell": rqs_cell, "Counted for": ", ".join(cleaners + inspectors)})
    if latest:
        lines.append(f"That is the latest tab it is on; it is on {len(seen)} synced tabs in all.")
    return Answer(" ".join(lines), table, [f"{log.tab(iso)} · {p.room}"], facts=facts)


def answer_room(log, p) -> Answer:
    s, e, note = log.clamp(p.start, p.end)
    if s > e:
        return _none_synced(log, p, {"dates": []})
    isos = [d for d in log.room_days.get(p.room, []) if s <= d <= e]
    if not isos:
        return Answer(f"{p.room} isn't on any tab {_span(s, e)}.", note=note)
    table, jobs = [], {}
    for iso in isos:
        credit = log.credit.get((iso, p.room), [])
        for row in _sheet_row(log, iso, p.room):
            job = {"FC": "Full Clean", "DC": "Deep Clean", "DS": "Daily Service", "DV": "Dust n Vac"}.get(row[1], row[1])
            jobs[job] = jobs.get(job, 0) + 1
            table.append({"Date": _d(iso), "Tab": log.tab(iso), "Job": job,
                          "Cleaned by": ", ".join(x for x, k in credit if k in CLEANED) or row[2],
                          "Inspected by": ", ".join(x for x, k in credit if k in INSPECTED) or row[3]})
    last = table[-1]
    mix = ", ".join(f"{n} {j}" for j, n in sorted(jobs.items(), key=lambda x: -x[1]))
    text = (f"**{p.room}** is on {len(isos)} tab{'s' * (len(isos) != 1)} {_span(s, e)}: {mix}. "
            f"Latest {last['Date']}: cleaned by {last['Cleaned by'] or 'nobody'}, "
            f"inspected by {last['Inspected by'] or 'nobody'}.")
    return Answer(text, table, [f"{log.tab(i)} · {p.room}" for i in isos], note=note, facts={"dates": isos})


def _role_of(log, person, asked) -> str:
    return asked or (log.people.get(person) or {}).get("role") or "hk"


def _count(t, role, job):
    """The one figure a question about `role` and `job` wants, from a tally."""
    if role == "rqs":
        return t.get("dv", 0) if job == "dv" else t.get("in", 0)
    return {"fc": t.get("fc", 0), "ds": t.get("ds", 0), "dv": t.get("dvc", 0)}.get(job, t.get("cleaned", 0))


def _what(role, job) -> str:
    if role == "rqs":
        return "Dust n Vac rooms inspected" if job == "dv" else "Full Clean rooms inspected"
    return {"fc": "Full Clean rooms cleaned", "ds": "Daily Service rooms cleaned",
            "dv": "Dust n Vac rooms cleaned"}.get(job, "rooms cleaned (Full Clean and Daily Service)")


def answer_count(log, p, person) -> Answer:
    s, e, note = log.clamp(p.start, p.end)
    role = _role_of(log, person, p.role)
    if s > e:
        return _none_synced(log, p, {"person": person, "role": role, "count": 0})
    by_day = (log.res.get("days") or {}).get(person, {})
    t = rd.tally(by_day, s, e, role)
    n = _count(t, role, p.job)
    days_with = sum(1 for iso, slot in by_day.items() if s <= iso <= e and
                    (slot.get("in") or slot.get("dv") if role == "rqs" else
                     slot.get("fc") or slot.get("ds") or slot.get("dvc")))
    verb = "inspected" if role == "rqs" else "cleaned"
    text = f"**{person}** {verb} **{n}** {_what(role, p.job).replace(' ' + verb, '')} {_span(s, e)}"
    if days_with:
        text += f", on {days_with} day{'s' * (days_with != 1)} ({n / days_with:.1f} a day)"
    text += "."
    if role == "rqs" and not p.job and t.get("dv"):
        text += f" Plus {t['dv']} Dust n Vac."
    if role == "hk" and not p.job:
        text += f" That is {t.get('fc', 0)} Full Clean and {t.get('ds', 0)} Daily Service"
        text += f", plus {t['dvc']} Dust n Vac." if t.get("dvc") else "."
    table = []
    keys = ("in", "dv") if role == "rqs" else ("fc", "ds", "dvc")
    for iso in sorted(by_day):
        if s <= iso <= e:
            slot = by_day[iso]
            row = {"Date": _d(iso), "Tab": log.tab(iso)}
            for k in keys:
                row[{**CLEANED, **INSPECTED}[k] if k != "in" else "Full Clean"] = len(slot.get(k, ()))
            if any(v for k, v in row.items() if k not in ("Date", "Tab")):
                table.append(row)
    return Answer(text, table, [r["Tab"] for r in table], note=note,
                  facts={"person": person, "role": role, "count": n, "start": s, "end": e})


def answer_top(log, p) -> Answer:
    s, e, note = log.clamp(p.start, p.end)
    if s > e:
        return _none_synced(log, p, {"ranking": []})
    role = p.role or "hk"
    n = p.top or 5
    out = []
    for person in log.names:
        if log.people[person].get("role") != role:
            continue
        t = rd.tally((log.res.get("days") or {}).get(person, {}), s, e, role)
        c = _count(t, role, p.job)
        if c or p.fewest:
            out.append((c, person))
    if p.fewest:
        out = [x for x in out if x[0]]          # fewest among those who did any
    out.sort(key=lambda x: (x[0] if p.fewest else -x[0], x[1]))
    if not out:
        return Answer(f"No {_what(role, p.job)} {_span(s, e)}.", note=note)
    table, rank, prev = [], 0, None
    for i, (c, person) in enumerate(out, 1):
        if c != prev:
            rank, prev = i, c
        table.append({"Rank": rank, "Person": person, "Rooms": c})
    shown = [r for r in table if r["Rank"] <= n]
    head = "Fewest" if p.fewest else "Most"
    text = f"{head} {_what(role, p.job)} {_span(s, e)}: " + " · ".join(
        f"{r['Rank']}. **{r['Person']}** {r['Rooms']}" for r in shown) + "."
    return Answer(text, shown, [f"{len([d for d in log.days if s <= d <= e])} tabs"], note=note,
                  facts={"ranking": [(r["Person"], r["Rooms"]) for r in shown], "role": role})


def answer_day(log, p, person) -> Answer:
    iso = p.start
    if iso not in log.days:
        return Answer(f"No tab is synced for {_d(iso)}.")
    slot = ((log.res.get("days") or {}).get(person, {})).get(iso, {})
    role = _role_of(log, person, p.role)
    keys = (INSPECTED if role == "rqs" else CLEANED)
    parts, table = [], []
    for k, label in keys.items():
        rooms = slot.get(k, [])
        if rooms:
            parts.append(f"{label} {len(rooms)}: {', '.join(rooms)}")
            table += [{"Room": r, "Job": label} for r in rooms]
    verb = "inspected" if role == "rqs" else "cleaned"
    if not parts:
        return Answer(f"**{person}** has no rooms {verb} on the {log.tab(iso)} tab.", cites=[log.tab(iso)],
                      facts={"person": person, "rooms": []})
    text = f"On {_d(iso)}, **{person}** {verb} {len(table)} room{'s' * (len(table) != 1)}. " + "; ".join(parts) + "."
    return Answer(text, table, [log.tab(iso)], facts={"person": person, "rooms": sorted(x["Room"] for x in table)})


HELP = ("I answer questions about the inspection sheet from the same numbers as the Report. Try: "
        "who cleaned a room on a day, a room's history, how many rooms someone cleaned or "
        "inspected over a period, the top inspectors or housekeepers, or which rooms someone had on a day.")


def answer(log, p: Plan) -> Answer:
    """The answer to a plan. Never raises on a bad plan: says what is missing."""
    a = None
    if p.intent in ("who", "room") and not p.room:
        a = Answer("Which room? Rooms look like 2307B.")
    elif p.intent in ("count", "day"):
        if not p.person:
            a = Answer("Whose rooms? Name the person, e.g. *how many rooms did Rosa clean this week*.")
        else:
            fits = resolve_loose(p.person, log.names)
            if len(fits) > 1:
                a = Answer(f'More than one person fits "{p.person}": {", ".join(fits)}. Which one?', choices=fits)
            elif not fits:
                near = closest(p.person, log.names)
                a = Answer(f'Nobody the Report counts is called "{p.person}".'
                           + (f" Did you mean {' or '.join(near)}?" if near else ""), choices=near)
            elif p.intent == "day" and not p.start:
                a = Answer(f"Which day for {fits[0]}?")
            else:
                a = answer_count(log, p, fits[0]) if p.intent == "count" else answer_day(log, p, fits[0])
    elif p.intent == "who":
        a = answer_who(log, p)
    elif p.intent == "room":
        a = answer_room(log, p)
    elif p.intent == "top":
        a = answer_top(log, p)
    if a is None:
        a = Answer(HELP)
    a.plan = p
    return a


def ask(log, q, today, use_claude=False, client=None) -> Answer:
    p, note = plan(q, today, log.first, log.last, use_claude, client)
    a = answer(log, p)
    a.note = " ".join(x for x in (a.note, note) if x)
    return a
