"""
ask_rag.py -- retrieval-augmented answers over GC8 Inspections (Hari, 5 Dec).

What the Ask page runs. A question goes through four steps:

  1. index     The synced sheet becomes documents a person could read: one per
               room on a tab (who cleaned it, who inspected it, as typed and as
               matched), one per person per day with work, and per week and per
               month a summary for each person and a ranking for each job. The
               counts in the summaries are the Report's own (report_data.tally),
               so a question about a total retrieves the total instead of asking
               a model to add up rows.
  2. retrieve  The question is read into filters -- room, person, dates, job --
               by ask_log's planner. The documents that fit are ranked by BM25 on
               the question's words, the kind of document the question needs
               first, and the best few are kept. A period that is not a whole
               week or month ("Nov 3 to Nov 9") gets its summary made on the spot,
               from the same tally.
  3. generate  Claude answers from those documents only. They go in as search
               results with citations on, so each sentence of the answer points at
               the records it came from.
  4. check     Every number and every person the answer names must be in the
               documents it was given. An answer that fails says so on the page.

Without a Claude key, steps 1, 2 and 4 still run and the answer is ask_log's
own sentence, made from the same documents' counts.

What reaches Claude: the question and the retrieved documents -- rooms, dates,
the housekeeper and RQS names on them, and their counts. Never a guest: the
4 PM sync keeps no guest column.
"""
import collections
import dataclasses
import datetime as _dt
import math
import os
import re

import ask_log
import report_data as rd

VERSION = 1
MODEL = os.environ.get("ASK_RAG_MODEL", ask_log.CLAUDE_MODEL)
K = 8                     # documents handed to Claude for one question
JOB = {"FC": "Full Clean", "DC": "Deep Clean", "DS": "Daily Service", "DV": "Dust n Vac"}


@dataclasses.dataclass
class Doc:
    id: str
    kind: str                 # row | day | summary | ranking | room
    title: str
    source: str
    text: str
    start: str                # ISO, the days the document covers
    end: str
    rooms: frozenset = frozenset()
    people: frozenset = frozenset()


# ── 1. the index ─────────────────────────────────────────────────────────────
def _d(iso, year=True) -> str:
    d = _dt.date.fromisoformat(iso)
    return f"{d:%b} {d.day}, {d.year}" if year else f"{d:%b} {d.day}"


def _span(s, e) -> str:
    return _d(s) if s == e else f"{_d(s, False)} to {_d(e)}"


def _periods(first, last):
    """(label, start, end) for every Monday-to-Sunday week and calendar month
    the synced days touch, cut to the synced days."""
    out = []
    f, l = _dt.date.fromisoformat(first), _dt.date.fromisoformat(last)
    w = f - _dt.timedelta(days=f.weekday())
    while w <= l:
        s, e = max(w, f), min(w + _dt.timedelta(days=6), l)
        out.append((f"Week of {_d(s.isoformat(), False)} to {_d(e.isoformat())}", s.isoformat(), e.isoformat()))
        w += _dt.timedelta(days=7)
    m = f.replace(day=1)
    while m <= l:
        nxt = (m.replace(day=28) + _dt.timedelta(days=4)).replace(day=1)
        s, e = max(m, f), min(nxt - _dt.timedelta(days=1), l)
        out.append((f"{m:%B %Y} ({_d(s.isoformat(), False)} to {_d(e.isoformat(), False)})", s.isoformat(), e.isoformat()))
        m = nxt
    return out


def _summary(log, person, s, e, label=None, keep_empty=True):
    """One person's numbers over s..e, in words, from report_data.tally. None
    for a period they did nothing in, unless `keep_empty` (an asked period's
    summary is kept, so "0 rooms" can be retrieved and said)."""
    role = (log.people.get(person) or {}).get("role", "hk")
    t = rd.tally((log.res.get("days") or {}).get(person, {}), s, e, role)
    if not keep_empty and not any(t.get(x) for x in ("in", "dv", "fc", "ds", "dvc")):
        return None
    label = label or _span(s, e)
    if role == "rqs":
        days = t.get("days_in", 0)
        text = (f"{label}. {person} (RQS) inspected {t.get('in', 0)} Full Clean rooms"
                + (f" on {days} days ({t['in'] / days:.1f} a day)" if days else "")
                + f", plus {t.get('dv', 0)} Dust n Vac rooms.")
    else:
        days = t.get("days_clean", 0)
        text = (f"{label}. {person} (housekeeper) cleaned {t.get('cleaned', 0)} rooms: "
                f"{t.get('fc', 0)} Full Clean and {t.get('ds', 0)} Daily Service"
                + (f", on {days} days" if days else "") + f"; plus {t.get('dvc', 0)} Dust n Vac rooms.")
    return Doc(f"sum:{person}:{s}:{e}", "summary", f"{person} · {label}",
               "Report counts", text, s, e, people=frozenset([person]))


_RANK_JOBS = {("rqs", ""): "Full Clean rooms inspected", ("rqs", "dv"): "Dust n Vac rooms inspected",
              ("hk", ""): "rooms cleaned (Full Clean and Daily Service)", ("hk", "fc"): "Full Clean rooms cleaned",
              ("hk", "ds"): "Daily Service rooms cleaned", ("hk", "dv"): "Dust n Vac rooms cleaned"}


def _ranking(log, role, job, s, e, label=None) -> Doc:
    """Everyone in a role ranked over s..e, ties sharing a rank -- the Report's counts."""
    rows = []
    for p in log.names:
        if log.people[p].get("role") != role:
            continue
        t = rd.tally((log.res.get("days") or {}).get(p, {}), s, e, role)
        c = ask_log._count(t, role, job)
        if c:
            rows.append((c, p))
    rows.sort(key=lambda x: (-x[0], x[1]))
    parts, rank, prev = [], 0, None
    for i, (c, p) in enumerate(rows, 1):
        if c != prev:
            rank, prev = i, c
        parts.append(f"{rank}. {p} {c}")
    label = label or _span(s, e)
    who = "RQS" if role == "rqs" else "Housekeepers"
    text = (f"{label}. {who} ranked by {_RANK_JOBS[(role, job)]}: " + "; ".join(parts) + "."
            if parts else f"{label}. No {_RANK_JOBS[(role, job)]}.")
    return Doc(f"rank:{role}:{job}:{s}:{e}", "ranking", f"{who} by {_RANK_JOBS[(role, job)]} · {label}",
               "Report counts", text, s, e, people=frozenset(p for _, p in rows))


def build(log) -> list:
    """Every document for the synced sheet."""
    docs = []
    by_room = collections.defaultdict(list)
    for iso in sorted(log.days):
        tab = log.tab(iso)
        for row in log.days[iso].get("rows", ()):
            room, fam, hskp, rqs_cell = row[:4]
            held = row[4] if len(row) > 4 else ""
            credit = log.credit.get((iso, room), [])
            cleaners = [p for p, k in credit if k in ask_log.CLEANED]
            inspectors = [p for p, k in credit if k in ask_log.INSPECTED]
            job = JOB.get(fam, fam or "no job")
            bits = [f"{_d(iso)} (tab {tab}). Room {room}, {job}."]
            if cleaners:
                bits.append(f"Cleaned by {', '.join(cleaners)} (typed \"{hskp}\").")
            elif hskp:
                bits.append(f"Housekeeper cell \"{hskp}\": not matched to anyone the report counts.")
            else:
                bits.append("No housekeeper on the sheet.")
            if held:
                bits.append(f"Not counted as an inspection: {held}.")
            elif inspectors:
                bits.append(f"Inspected by {', '.join(inspectors)} (typed \"{rqs_cell}\").")
            elif rqs_cell:
                bits.append(f"RQS cell \"{rqs_cell}\": not counted as an RQS inspection.")
            docs.append(Doc(f"row:{iso}:{room}:{fam}", "row", f"{room} · {_d(iso, False)}",
                            f"GC8 Inspections, tab {tab}", " ".join(bits), iso, iso,
                            frozenset([room]), frozenset(cleaners + inspectors)))
            by_room[room].append((iso, job, cleaners, inspectors))
    for person, by_day in (log.res.get("days") or {}).items():
        if person not in log.people:
            continue
        for iso, slot in sorted(by_day.items()):
            parts = []
            for key, label in list(ask_log.CLEANED.items()) + list(ask_log.INSPECTED.items()):
                rooms = slot.get(key, [])
                if rooms:
                    verb = "inspected" if key in ask_log.INSPECTED else "cleaned"
                    parts.append(f"{verb} {len(rooms)} {label} ({', '.join(sorted(rooms))})")
            if parts:
                docs.append(Doc(f"day:{person}:{iso}", "day", f"{person} · {_d(iso, False)}",
                                f"GC8 Inspections, tab {log.tab(iso)}",
                                f"{_d(iso)} (tab {log.tab(iso)}). {person} " + "; ".join(parts) + ".",
                                iso, iso, frozenset(sum((slot.get(k, []) for k in slot if k != "sched"), [])),
                                frozenset([person])))
    if log.first:
        for label, s, e in _periods(log.first, log.last):
            for person in log.names:
                d = _summary(log, person, s, e, label, keep_empty=False)
                if d:
                    docs.append(d)
            for role, job in _RANK_JOBS:
                docs.append(_ranking(log, role, job, s, e, label))
            month = s[:7]
            if label[0] != "W":            # room histories by month
                for room, visits in by_room.items():
                    seen = [v for v in visits if s <= v[0] <= e]
                    if seen:
                        lines = "; ".join(f"{_d(i, False)} {j}, cleaned by {', '.join(c) or 'nobody matched'}"
                                          + (f", inspected by {', '.join(n)}" if n else "") for i, j, c, n in seen)
                        docs.append(Doc(f"room:{room}:{month}", "room", f"{room} · {label}", "GC8 Inspections",
                                        f"{label}. Room {room} is on {len(seen)} tabs: {lines}.", s, e,
                                        frozenset([room]), frozenset(sum((c + n for _, _, c, n in seen), []))))
    return docs


# ── 2. retrieve ──────────────────────────────────────────────────────────────
def _tokens(s) -> list:
    return re.findall(r"[a-z0-9]+", ask_log._ascii(s).lower())


class Index:
    """The documents with a BM25 table over their words."""

    def __init__(self, log, docs=None):
        self.log = log
        self.docs = docs if docs is not None else build(log)
        self.tf = [collections.Counter(_tokens(d.text + " " + d.title)) for d in self.docs]
        self.len = [sum(c.values()) for c in self.tf]
        self.avg = (sum(self.len) / len(self.len)) if self.len else 1.0
        df = collections.Counter()
        for c in self.tf:
            df.update(c.keys())
        n = len(self.docs)
        self.idf = {w: math.log(1 + (n - f + 0.5) / (f + 0.5)) for w, f in df.items()}
        self.by_id = {d.id: i for i, d in enumerate(self.docs)}

    def bm25(self, i, words, k1=1.2, b=0.75) -> float:
        tf, s = self.tf[i], 0.0
        for w in words:
            f = tf.get(w, 0)
            if f:
                s += self.idf.get(w, 0.0) * f * (k1 + 1) / (f + k1 * (1 - b + b * self.len[i] / self.avg))
        return s


# The documents each kind of question needs, best first.
_WANTS = {"who": ("row", "room", "day"), "room": ("room", "row"), "count": ("summary", "day"),
          "top": ("ranking", "summary"), "day": ("day", "row"), "help": ("summary", "ranking", "room", "day", "row")}


@dataclasses.dataclass
class Retrieved:
    plan: ask_log.Plan
    docs: list
    person: str = ""
    considered: int = 0
    choices: list = dataclasses.field(default_factory=list)
    note: str = ""


def retrieve(index, q, plan, k=K) -> Retrieved:
    log = index.log
    person = ""
    if plan.person and plan.intent in ("count", "day"):      # questions about a person
        fits = ask_log.resolve_loose(plan.person, log.names)
        if len(fits) > 1:
            return Retrieved(plan, [], choices=fits)
        if not fits:                                         # nobody by that name: nothing to read
            return Retrieved(plan, [], note="nobody")
        person = fits[0]
    s, e = plan.start or "", plan.end or ""
    if plan.intent in ("count", "top", "room") and not (s or e):
        s, e = log.first, log.last
    if plan.intent == "who" and plan.room and not s:
        seen = log.room_days.get(plan.room, [])
        s = e = seen[-1] if seen else ""
    made = []                                   # the asked period's own summary, made from the tally
    if s and e and s <= e and s <= log.last and e >= log.first:
        cs, ce = max(s, log.first), min(e, log.last)
        if plan.intent == "count" and person:
            made.append(_summary(log, person, cs, ce))
        if plan.intent == "top":
            made.append(_ranking(log, plan.role or "hk", plan.job, cs, ce))

    def fits(d):
        if plan.room and plan.room not in d.rooms:
            return False
        if person and person not in d.people:
            return False
        if s and e and (d.end < s or d.start > e):
            return False
        # A total or a ranking is only good for a period inside the one asked:
        # October's figure is no answer to "Oct 28 to Nov 3".
        if d.kind in ("summary", "ranking") and s and e and not (s <= d.start and d.end <= e):
            return False
        if plan.intent == "who" and d.kind == "row" and s and d.start != s:
            return False
        return True

    wants = _WANTS.get(plan.intent, _WANTS["help"])
    words = _tokens(q) + _tokens(person) + _tokens(plan.room)
    filtered = bool(plan.room or person or (s and e))
    pool = [i for i, d in enumerate(index.docs) if (fits(d) if filtered else True) and d.kind in wants]
    scored = sorted(pool, key=lambda i: (wants.index(index.docs[i].kind), -index.bm25(i, words),
                                         index.docs[i].start))
    if plan.intent == "room":                   # a room's history reads in date order
        scored.sort(key=lambda i: (wants.index(index.docs[i].kind), index.docs[i].start))
    chosen = [index.docs[i] for i in scored]
    keep = (made + [d for d in chosen if d.id not in {m.id for m in made}])[:k]
    return Retrieved(plan, keep, person=person, considered=len(pool) + len(made))


# ── 3. generate ──────────────────────────────────────────────────────────────
# Kept word for word between calls.
SYSTEM = """You answer questions about a hotel's housekeeping inspection log for the managers who run it. Each question comes with search results: records from the log. Answer from those records only.

- Totals and rankings: use the records whose source is "Report counts". Their numbers are the official report's. Never add up individual room records to make a total of your own.
- Name people, rooms and dates exactly as the records do.
- If the records do not hold the answer, say what is missing. Do not guess.
- Be brief: one to three sentences. Use a short list only when the question asks for several items."""


@dataclasses.dataclass
class Generated:
    text: str                                   # the answer, with [n] marks for its sources
    cited: list                                 # the 1-based numbers of the documents cited


def generate(q, docs, client=None, today=None):
    """(Generated, "") -- Claude's answer from `docs` -- or (None, why) when
    Claude can't be used."""
    try:
        import anthropic
    except ImportError:
        return None, "the anthropic package is not installed"
    today = today or _dt.date.today()
    content = [{"type": "search_result", "source": d.source, "title": d.title,
                "content": [{"type": "text", "text": d.text}], "citations": {"enabled": True}} for d in docs]
    content.append({"type": "text", "text": f"Today is {today.isoformat()}.\n\nQuestion: {q}"})
    try:
        client = client or anthropic.Anthropic()
        resp = client.beta.messages.create(
            model=MODEL, max_tokens=4000, system=SYSTEM,
            messages=[{"role": "user", "content": content}],
            output_config={"effort": "low"},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default")
    except anthropic.AuthenticationError:
        return None, "the Claude key was refused"
    except anthropic.RateLimitError:
        return None, "Claude is busy (rate limit)"
    except anthropic.APIConnectionError:
        return None, "Claude could not be reached"
    except anthropic.APIStatusError as ex:
        return None, f"Claude answered {ex.status_code}"
    except anthropic.AnthropicError as ex:
        return None, f"Claude is not set up ({type(ex).__name__})"
    if resp.stop_reason == "refusal":
        return None, "Claude declined the question"
    parts, cited = [], []
    for block in resp.content:
        if block.type != "text":
            continue
        marks = []
        for c in getattr(block, "citations", None) or []:
            n = getattr(c, "search_result_index", None)
            if n is not None and n + 1 not in marks:
                marks.append(n + 1)
        parts.append(block.text + "".join(f" [{m}]" for m in marks))
        cited += [m for m in marks if m not in cited]
    text = "".join(parts).strip()
    if not text:
        return None, "Claude returned no answer"
    return Generated(text, cited), ""


# ── 4. check ─────────────────────────────────────────────────────────────────
def check(answer, docs, q="", names=()) -> list:
    """What in the answer isn't in the documents: numbers first, then people."""
    body = " ".join(d.text + " " + d.title for d in docs) + " " + q
    have = set(re.findall(r"\b\d+(?:\.\d+)?\b", body))
    plain = re.sub(r"\[\d+\]", " ", answer)
    out = [f"the number {n} is not in the records" for n in dict.fromkeys(re.findall(r"\b\d+(?:\.\d+)?\b", plain))
           if n not in have]
    for p in names:
        if p in plain and p not in body:
            out.append(f"{p} is not in the records")
    return out


# ── the whole question ───────────────────────────────────────────────────────
@dataclasses.dataclass
class Result:
    text: str
    sources: list                       # the documents, numbered from 1
    plan: ask_log.Plan
    generated: bool = False
    cited: list = dataclasses.field(default_factory=list)
    ok: bool = True
    problems: list = dataclasses.field(default_factory=list)
    choices: list = dataclasses.field(default_factory=list)
    considered: int = 0
    notes: list = dataclasses.field(default_factory=list)
    facts: dict = dataclasses.field(default_factory=dict)


def ask(index, q, today, use_claude=False, client=None, k=K) -> Result:
    log = index.log
    plan, why = ask_log.plan(q, today, log.first, log.last, use_claude, client)
    notes = [why] if why else []
    if plan.intent == "help" or (plan.intent in ("who", "room") and not plan.room):
        a = ask_log.answer(log, plan)
        return Result(a.text, [], plan, notes=notes)
    got = retrieve(index, q, plan, k)
    if got.choices:
        return Result(f'More than one person fits "{plan.person}": {", ".join(got.choices)}. Which one?',
                      [], plan, choices=got.choices, notes=notes)
    # Without Claude, or when it can't answer: ask_log's own sentence, from the same counts.
    plain = ask_log.answer(log, plan)
    r = Result(plain.text, got.docs, plan, considered=got.considered, notes=notes,
               choices=plain.choices, facts=plain.facts)
    if use_claude and got.docs:
        g, why = generate(q, got.docs, client, today)
        if g:
            r.problems = check(g.text, got.docs, q, log.names)
            r.text, r.generated, r.cited, r.ok = g.text, True, g.cited, not r.problems
        else:
            r.notes.append(f"Answered without Claude: {why}.")
    return r
