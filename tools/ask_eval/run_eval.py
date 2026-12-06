"""
Score the Ask page on a made-up resort's sheet (Hari, 5 Dec).

    python tools/ask_eval/run_eval.py            # the rules planner, no key needed
    python tools/ask_eval/run_eval.py --claude   # Claude plans each question (needs a key)

make_demo_log.py writes a workbook laid out like GC8 Inspections, with its
quirks, and the true answer to every question. The workbook then goes through
the app's own path -- report_data.read_workbook, its Directory and build -- so a
wrong answer can come from reading the tabs, from matching a typed name, from
the plan or from the count, and each one counts against the score. The true
answers come from the generator, never from the app.

No real names, rooms or counts are used, so the questions and the score can be
shown anywhere.
"""
import argparse
import collections
import datetime as dt
import json
import os
import random
import re
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))
sys.path.insert(0, HERE)
import ask_log            # noqa: E402
import ask_rag            # noqa: E402
import make_demo_log      # noqa: E402
import report_data as rd  # noqa: E402

TODAY = dt.date(2026, 12, 5)
INSPECTED_JOBS = ("Full Clean", "Deep Clean")
CLEANED_JOBS = ("Full Clean", "Deep Clean", "Daily Service")


def load(folder):
    make_demo_log.main(folder)
    read = rd.read_workbook(os.path.join(folder, "demo_inspection_log.xlsx"), year=2026)
    days = read["days"]
    truth = json.load(open(os.path.join(folder, "truth.json")))
    # The staff schedule: everyone on the days the sheet has them, in their team.
    sched = {}
    for t in truth:
        for p in t["housekeepers"]:
            sched.setdefault(p, {}).setdefault(t["date"], set()).add("hk")
        for p in t["inspectors"]:
            sched.setdefault(p, {}).setdefault(t["date"], set()).add("rqs")
    roster = {p: {iso: [(g, "", "working", "ON") for g in sorted(gs)] for iso, gs in d.items()}
              for p, d in sched.items()}
    directory = rd.Directory(list(roster))
    res = rd.build(days, roster, set(), directory)
    res.update(first=min(days), last=max(days), names=directory.names,
               tabs={iso: d["tab"] for iso, d in days.items()})
    return ask_log.Log(res, days), truth, read["checks"], res


# ── the true answers, from what the generator did ────────────────────────────
class Truth:
    def __init__(self, rows):
        self.rows = rows
        self.hk = sorted({p for t in rows for p in t["housekeepers"]})
        self.rqs = sorted({t["inspectors"][0] for t in rows if t["inspectors"]})

    def at(self, iso, room):
        return [t for t in self.rows if t["date"] == iso and t["room"] == room]

    def count(self, person, role, job, s, e):
        n = 0
        for t in self.rows:
            if not (s <= t["date"] <= e):
                continue
            if role == "rqs":
                ok = t["inspectors"] and t["inspectors"][0] == person
                jobs = ("Dust n Vac",) if job == "dv" else INSPECTED_JOBS
            else:
                ok = person in t["housekeepers"]
                jobs = {"fc": ("Full Clean", "Deep Clean"), "ds": ("Daily Service",),
                        "dv": ("Dust n Vac",)}.get(job, CLEANED_JOBS)
            n += bool(ok and t["service"] in jobs)
        return n

    def ranking(self, role, job, s, e, n, fewest=False):
        out = sorted(((self.count(p, role, job, s, e), p) for p in (self.rqs if role == "rqs" else self.hk)),
                     key=lambda x: (x[0] if fewest else -x[0], x[1]))
        out = [x for x in out if x[0]]
        ranked, rank, prev = [], 0, None
        for i, (c, p) in enumerate(out, 1):
            if c != prev:
                rank, prev = i, c
            if rank <= n:
                ranked.append((p, c))
        return ranked

    def rooms(self, person, role, iso):
        if role == "rqs":
            return sorted(t["room"] for t in self.rows if t["date"] == iso and t["inspectors"]
                          and t["inspectors"][0] == person)
        return sorted(t["room"] for t in self.rows if t["date"] == iso and person in t["housekeepers"])

    def dates(self, room, s, e):
        return sorted({t["date"] for t in self.rows if t["room"] == room and s <= t["date"] <= e})


# ── the questions ────────────────────────────────────────────────────────────
def day_text(iso, style):
    d = dt.date.fromisoformat(iso)
    return [f"{d:%b} {d.day}", f"{d:%B} {d.day}", f"{d.month}/{d.day}", f"{d.day} {d:%b}",
            f"{d:%b} {d.day}th" if d.day not in (1, 2, 3, 21, 22, 23, 31) else f"{d:%b} {d.day}"][style % 5]


def typed(name, style):
    first, last = name.split()
    if first == "Luis":
        return [f"Luis {last[0]}.", name, f"luis {last.lower()}"][style % 3]
    swap = first[0] + first[2] + first[1] + first[3:] if len(first) >= 5 else first
    return [first, f"{first} {last[0]}.", name.lower(), last, swap, f"{first[0]}. {last}"][style % 6]


def questions(truth, R):
    qs = []
    rows = [t for t in truth.rows]
    for k in range(14):
        t = R.choice(rows)
        form = ["Who cleaned {r} on {d}?", "who did {r} {d}", "Which housekeeper had {r} on {d}?",
                "who was in {rl} on {d}", "Who cleaned room {r}, {d}?"][k % 5]
        q = form.format(r=t["room"], rl=t["room"].lower(), d=day_text(t["date"], k))
        qs.append(("who cleaned", q, {"date": t["date"], "cleaned_by": sorted(set().union(*[set(x["housekeepers"]) for x in truth.at(t["date"], t["room"])]))}))
    insp = [t for t in rows if t["inspectors"] and t["service"] in INSPECTED_JOBS]
    for k in range(6):
        t = R.choice(insp)
        form = ["Who inspected {r} on {d}?", "which RQS signed off {r} {d}", "who checked {r} on {d}?"][k % 3]
        q = form.format(r=t["room"], d=day_text(t["date"], k + 1))
        qs.append(("who inspected", q, {"date": t["date"], "inspected_by": [t["inspectors"][0]]}))
    periods = [("in October", "2026-10-01", "2026-10-31"), ("in November", "2026-11-01", "2026-11-30"),
               ("last week", "2026-11-23", "2026-11-29"), ("between Nov 3 and Nov 9", "2026-11-03", "2026-11-09"),
               ("since Nov 20", "2026-11-20", "2026-11-30"), ("from 10/12 to 10/18", "2026-10-12", "2026-10-18")]
    hk_people = [p for p in truth.hk if not p.startswith("Luis")]
    for k in range(6):
        p, (pt, s, e) = R.choice(hk_people), periods[k % len(periods)]
        job = ["", "fc", "", "ds", "", "dv"][k]
        jt = {"": "rooms", "fc": "Full Cleans", "ds": "Daily Service rooms", "dv": "Dust n Vac rooms"}[job]
        q = [f"How many {jt} did {typed(p, k)} clean {pt}?", f"number of {jt} {typed(p, k)} cleaned {pt}",
             f"How many {jt} has {typed(p, k)} done {pt}?"][k % 3]
        qs.append(("count", q, {"person": p, "count": truth.count(p, "hk", job, s, e)}))
    for k in range(6):
        p, (pt, s, e) = R.choice(truth.rqs), periods[(k + 2) % len(periods)]
        job = "dv" if k == 5 else ""
        q = [f"How many rooms did {typed(p, k + 1)} inspect {pt}?", f"{typed(p, k + 1)} inspections {pt}",
             f"how many dust n vac rooms did {typed(p, k + 1)} inspect {pt}"][2 if job else k % 2]
        qs.append(("count", q, {"person": p, "count": truth.count(p, "rqs", job, s, e)}))
    tops = [("Top 3 inspectors in October", "rqs", "", "2026-10-01", "2026-10-31", 3),
            ("Who inspected the most rooms last week?", "rqs", "", "2026-11-23", "2026-11-29", 5),
            ("top 5 housekeepers in November", "hk", "", "2026-11-01", "2026-11-30", 5),
            ("Who cleaned the most Daily Service rooms in October?", "hk", "ds", "2026-10-01", "2026-10-31", 5),
            ("rank the housekeepers by full cleans between Nov 9 and Nov 15", "hk", "fc", "2026-11-09", "2026-11-15", 5),
            ("top 3 RQS since Nov 16", "rqs", "", "2026-11-16", "2026-11-30", 3)]
    for q, role, job, s, e, n in tops:
        qs.append(("top", q, {"ranking": truth.ranking(role, job, s, e, n)}))
    for k in range(6):
        t = R.choice(rows)
        p = t["housekeepers"][0] if k % 2 == 0 or not t["inspectors"] else t["inspectors"][0]
        role = "hk" if p in t["housekeepers"] else "rqs"
        verb = "clean" if role == "hk" else "inspect"
        q = [f"Which rooms did {typed(p, k)} {verb} on {day_text(t['date'], k)}?",
             f"what rooms did {typed(p, k)} {verb} {day_text(t['date'], k + 2)}"][k % 2]
        qs.append(("day", q, {"person": p, "rooms": truth.rooms(p, role, t["date"])}))
    for k in range(4):
        room = R.choice(rows)["room"]
        pt, s, e = [("in October", "2026-10-01", "2026-10-31"), ("in November", "2026-11-01", "2026-11-30")][k % 2]
        q = [f"history of {room} {pt}", f"When was {room} cleaned {pt}?"][k % 2]
        qs.append(("room", q, {"dates": truth.dates(room, s, e)}))
    qs.append(("ask back", "How many rooms did Luis clean in October?", {"choices": ["Luis Ortiz", "Luis Paredes"]}))
    qs.append(("ask back", "which rooms did luis inspect on Nov 3", {"choices": ["Luis Ortiz", "Luis Paredes"]}))
    qs.append(("not found", "How many rooms did Zelda clean in November?", {"unknown": True}))
    qs.append(("off topic", "What is the guest's phone number in 2104A?", {"help": True}))
    qs.append(("off topic", "Who will clean 1203A tomorrow?", {"help": True}))
    qs.append(("off topic", "What is Rosa's pay rate?", {"help": True}))
    return qs


def heldout(truth, R):
    """Questions worded unlike the ones the planner was tuned on: the score that
    says how it does on questions nobody wrote it for."""
    qs, rows = [], truth.rows
    fc = [t for t in rows if t["service"] == "Full Clean" and t["inspectors"]]
    t = R.choice(fc)
    qs.append(("who cleaned", f"Can you tell me who did the full clean in {t['room']} on {day_text(t['date'], 1)}?",
               {"date": t["date"], "cleaned_by": sorted(t["housekeepers"])}))
    t = R.choice(rows)
    qs.append(("who cleaned", f"Who was the housekeeper for {t['room']} {day_text(t['date'], 3)}?",
               {"date": t["date"], "cleaned_by": sorted(t["housekeepers"])}))
    t = R.choice(rows)
    qs.append(("who cleaned", f"{t['room']} on {day_text(t['date'], 2)}: who cleaned it?",
               {"date": t["date"], "cleaned_by": sorted(t["housekeepers"])}))
    t = R.choice(fc)
    qs.append(("who inspected", f"Who signed off on room {t['room']} {day_text(t['date'], 0)}?",
               {"date": t["date"], "inspected_by": [t["inspectors"][0]]}))
    t = R.choice(fc)
    qs.append(("who inspected", f"Which inspector looked at {t['room']} on {day_text(t['date'], 1)}?",
               {"date": t["date"], "inspected_by": [t["inspectors"][0]]}))
    hk = [p for p in truth.hk if not p.startswith("Luis")]
    p = R.choice(hk)
    qs.append(("count", f"How many check outs did {p.split()[0]} finish in November?",
               {"person": p, "count": truth.count(p, "hk", "fc", "2026-11-01", "2026-11-30")}))
    p = R.choice(truth.rqs)
    qs.append(("count", f"Total rooms inspected by {p} in October",
               {"person": p, "count": truth.count(p, "rqs", "", "2026-10-01", "2026-10-31")}))
    p = R.choice(hk)
    qs.append(("count", f"{p.split()[0]} rooms last week",
               {"person": p, "count": truth.count(p, "hk", "", "2026-11-23", "2026-11-29")}))
    p = R.choice(hk)
    qs.append(("count", f"count of rooms for {p} from Oct 5 to Oct 11",
               {"person": p, "count": truth.count(p, "hk", "", "2026-10-05", "2026-10-11")}))
    p = R.choice(hk)
    qs.append(("count", f"how many rooms did {p.split()[0].lower()} clean yesterday",
               {"person": p, "count": 0}))
    p = R.choice(truth.rqs)
    qs.append(("count", f"how many rooms has {p.split()[1]} inspected since Nov 9?",
               {"person": p, "count": truth.count(p, "rqs", "", "2026-11-09", "2026-11-30")}))
    qs.append(("top", "Show me everyone ranked by inspections in November",
               {"ranking": truth.ranking("rqs", "", "2026-11-01", "2026-11-30", 5)}))
    qs.append(("top", "Which RQS inspected the fewest rooms in October?",
               {"ranking": truth.ranking("rqs", "", "2026-10-01", "2026-10-31", 5, fewest=True)}))
    qs.append(("top", "Best housekeeper by daily services last week",
               {"ranking": truth.ranking("hk", "ds", "2026-11-23", "2026-11-29", 5)}))
    qs.append(("top", "Who had the most dust n vac rooms in November?",
               {"ranking": truth.ranking("hk", "dv", "2026-11-01", "2026-11-30", 5)}))
    qs.append(("top", "Give me the top 10 housekeepers for October",
               {"ranking": truth.ranking("hk", "", "2026-10-01", "2026-10-31", 10)}))
    qs.append(("top", "Who cleaned the most rooms?",
               {"ranking": truth.ranking("hk", "", "2026-10-01", "2026-11-30", 5)}))
    t = R.choice(rows)
    p = t["housekeepers"][0]
    qs.append(("day", f"List {p.split()[0]}'s rooms on {day_text(t['date'], 0)}",
               {"person": p, "rooms": truth.rooms(p, "hk", t["date"])}))
    t = R.choice(rows)
    p = t["housekeepers"][0]
    qs.append(("day", f"What did {p} do on {day_text(t['date'], 1)}?",
               {"person": p, "rooms": truth.rooms(p, "hk", t["date"])}))
    t = R.choice(fc)
    p = t["inspectors"][0]
    qs.append(("day", f"rooms {p.split()[0]} inspected on {day_text(t['date'], 2)}",
               {"person": p, "rooms": truth.rooms(p, "rqs", t["date"])}))
    room = R.choice(rows)["room"]
    qs.append(("room", f"When did {room} get cleaned in November?",
               {"dates": truth.dates(room, "2026-11-01", "2026-11-30")}))
    room = R.choice(rows)["room"]
    qs.append(("room", f"Has {room} been inspected this month?", {"dates": []}))
    room = R.choice(rows)["room"]
    qs.append(("room", f"{room} history", {"dates": truth.dates(room, "2026-10-01", "2026-11-30")}))
    qs.append(("off topic", "Who cleaned room 9999Z?", {"help_or_ask": True}))
    qs.append(("off topic", "What's the weather in Breckenridge?", {"help": True}))
    return qs


def evidence(r, gold):
    """Did retrieval hand Claude the records that hold the true answer? `r` is
    an ask_rag.Result; its sources are what Claude would read."""
    docs = r.sources
    if "cleaned_by" in gold or "inspected_by" in gold:
        return any(d.id.startswith(f"row:{gold['date']}:") and d.kind == "row" and
                   all(p in d.text for p in gold.get("cleaned_by", []) + gold.get("inspected_by", [])) for d in docs)
    if "count" in gold:
        n = gold["count"]
        forms = (f"inspected {n} Full Clean", f"plus {n} Dust n Vac", f"cleaned {n} rooms",
                 f": {n} Full Clean and", f"and {n} Daily Service")
        found = any(d.kind == "summary" and gold["person"] in d.people and any(f in d.text for f in forms)
                    for d in docs)
        return found or (n == 0 and not any(d.kind == "summary" for d in docs))
    if "ranking" in gold:
        return any(d.kind == "ranking" and all(f"{p} {c}" in d.text for p, c in gold["ranking"]) for d in docs) \
            or not gold["ranking"]
    if "rooms" in gold:
        return not gold["rooms"] or any(d.kind == "day" and gold["person"] in d.people and
                                        all(x in d.text for x in gold["rooms"]) for d in docs)
    if "dates" in gold:
        covered = set()
        for d in docs:
            if d.kind == "row":
                covered.add(d.start)
            elif d.kind == "room":
                covered |= {iso for iso in gold["dates"] if d.start <= iso <= d.end}
        return set(gold["dates"]) <= covered
    if "choices" in gold:
        return sorted(r.choices) == gold["choices"]
    return not docs                                  # off topic / nobody: nothing should be retrieved


def says(r, gold):
    """Does Claude's answer state the true answer? Names, counts, rooms, dates."""
    t = r.text
    if "cleaned_by" in gold:
        return all(p in t for p in gold["cleaned_by"])
    if "inspected_by" in gold:
        return all(p in t for p in gold["inspected_by"])
    if "count" in gold:
        return bool(re.search(rf"(?<![\d.]){gold['count']}(?![\d.])", t))
    if "ranking" in gold:
        return all(p in t for p, _ in gold["ranking"][:3])
    if "rooms" in gold:
        return all(x in t for x in gold["rooms"]) if gold["rooms"] else not re.search(r"\b\d{4}[A-I]\b", t)
    if "dates" in gold:
        return len(re.findall(r"\b(?:Oct|Nov|Dec)\w* \d{1,2}\b", t)) >= min(len(gold["dates"]), 3) or not gold["dates"]
    return True


def check(a, gold):
    if gold.get("help_or_ask"):
        return a.plan.intent == "help" or "Which room" in a.text
    f = a.facts
    if "cleaned_by" in gold:
        return f.get("date") == gold["date"] and f.get("cleaned_by") == gold["cleaned_by"]
    if "inspected_by" in gold:
        return f.get("date") == gold["date"] and f.get("inspected_by") == gold["inspected_by"]
    if "count" in gold:
        return f.get("person") == gold["person"] and f.get("count") == gold["count"]
    if "ranking" in gold:
        return [tuple(x) for x in f.get("ranking", [])] == [tuple(x) for x in gold["ranking"]]
    if "rooms" in gold:
        return f.get("person") == gold["person"] and f.get("rooms") == gold["rooms"]
    if "dates" in gold:
        return f.get("dates") == gold["dates"]
    if "choices" in gold:
        return sorted(a.choices) == gold["choices"]
    if gold.get("unknown"):
        return not f and "Nobody" in a.text
    if gold.get("help"):
        return a.plan.intent == "help"
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--claude", action="store_true",
                    help="Claude reads the questions and, with --rag, writes the answers (needs a key)")
    ap.add_argument("--rag", action="store_true", help="score the RAG pipeline (ask_rag): retrieval, then answers")
    ap.add_argument("--show", action="store_true", help="print every question and answer")
    args = ap.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        log, rows, checks, res = load(tmp)
    truth = Truth(rows)
    sets = {"tuned on": questions(truth, random.Random(7)), "held out": heldout(truth, random.Random(11))}
    index = None
    if args.rag:
        t0 = time.perf_counter()
        index = ask_rag.Index(log)
        kinds = collections.Counter(d.kind for d in index.docs)
        print(f"Index: {len(index.docs)} documents ({', '.join(f'{n} {k}' for k, n in kinds.most_common())}) "
              f"in {time.perf_counter() - t0:.1f}s")
    scores, misses, rag = {}, [], collections.defaultdict(lambda: [0, 0, 0, 0, 0])
    for name, qs in sets.items():
        by = scores[name] = collections.defaultdict(lambda: [0, 0])
        for kind, q, gold in qs:
            if index:
                r = ask_rag.ask(index, q, TODAY, use_claude=args.claude)
                a = ask_log.Answer(r.text, choices=r.choices, facts=r.facts, plan=r.plan)
                found = evidence(r, gold)
                rag[name][0] += 1
                rag[name][1] += found
                if r.generated:
                    rag[name][2] += 1
                    rag[name][3] += says(r, gold)
                    rag[name][4] += r.ok
                if not found:
                    misses.append(f"[NOT RETRIEVED] {name} / {kind}: {q}\n      sources "
                                  + "; ".join(d.id for d in r.sources[:6]) + f"\n      want {gold}")
            else:
                a = ask_log.ask(log, q, TODAY, use_claude=args.claude)
            ok = check(a, gold) if not (index and a.plan and r.generated) else says(r, gold)
            by[kind][0] += ok
            by[kind][1] += 1
            if args.show or not ok:
                line = (f"[{'ok' if ok else 'MISS'}] {name} / {kind}: {q}\n      -> {a.text[:220]}"
                        + ("" if ok else f"\n      want {gold}\n      plan {a.plan}"))
                print(line) if args.show else misses.append(line)
    for name, (n, found, gen, right, grounded) in rag.items():
        line = f"RAG {name}: records holding the answer retrieved for {found}/{n} ({100 * found / n:.0f}%)"
        if gen:
            line += (f"; Claude's answer right {right}/{gen} ({100 * right / gen:.0f}%), "
                     f"every number and name in its records {grounded}/{gen}")
        print(line)
    # How well the app's own reading matched the typed names on the sheet.
    loose = collections.Counter()
    for lo in res.get("loose", {}).values():
        for k, v in lo.items():
            loose[k] += sum(v.values()) if isinstance(v, dict) else v
    cells = sum(len(t["housekeepers"]) + bool(t["inspectors"]) for t in rows)
    unmatched = loose["cl_unknown"] + loose["in_unknown"]
    print(f"Planner: {'Claude (' + ask_log.CLAUDE_MODEL + ')' if args.claude else 'rules'}")
    print(f"Sheet: {len(log.days)} tabs, {len(rows)} room rows; typed names not matched to a person: "
          f"{unmatched} of {cells} ({100 * (1 - unmatched / cells):.1f}% matched)")
    for name, by in scores.items():
        total_ok, total = sum(v[0] for v in by.values()), sum(v[1] for v in by.values())
        print(f"{name}: {total_ok}/{total} ({100 * total_ok / total:.0f}%)  "
              + "  ".join(f"{kind} {ok}/{n}" for kind, (ok, n) in by.items()))
    for m in misses:
        print(m)


if __name__ == "__main__":
    main()
