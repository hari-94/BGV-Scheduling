"""
Ask — questions about GC8 Inspections in plain words, answered by retrieval-
augmented generation over the synced sheet (Hari, 5 Dec).

"Who cleaned 2307B on Nov 14", "how many rooms did Carmen inspect in November",
"top 5 housekeepers last week". ask_rag does the work (index, retrieve,
generate, check); this page draws the conversation and, under each answer, the
records it was written from. Managers only, as the Report is: it names people
and their counts.

With ANTHROPIC_API_KEY in the app's secrets, Claude reads each question and
writes the answer from the retrieved records, citing them. What it is sent: the
question and those records -- rooms, dates, the housekeeper and RQS names on
them and their counts; the sync keeps no guest data. Without a key the same
records are retrieved and the answer is made from their counts.

The page writes nothing.
"""
import datetime as _dt
import hashlib
import html
import json
import os
import re
import sys

import streamlit as st

sys.path.insert(0, os.path.dirname(os.path.dirname(__file__)))
import auth, clock, db, ui            # noqa: E402
import fresh                          # noqa: E402
import report_data as rd              # noqa: E402
import ask_log                        # noqa: E402
import ask_rag                        # noqa: E402

# A running app keeps the modules it imported first (CLAUDE.md); a stale copy
# is reloaded rather than crashing the page.
if getattr(rd, "VERSION", 0) < 5 or getattr(ask_log, "VERSION", 0) < 1 or getattr(ask_rag, "VERSION", 0) < 1:
    import importlib
    rd = importlib.reload(rd)
    ask_log = importlib.reload(ask_log)
    ask_rag = importlib.reload(ask_rag)

st.set_page_config(page_title="Ask", page_icon="💬", layout="wide")
st.markdown("""<style>
.block-container{max-width:min(1200px,97%);}
[data-testid='stSidebarNav']{display:none!important;}
.ak-h1{font-size:1.55rem;font-weight:800;color:#16202e;margin:0;line-height:1.2}
.ak-src{font-size:.8rem;color:#5b6675;margin:3px 0 12px}
.ak-meta{font-size:.74rem;color:#6a7686;margin:4px 0 0;line-height:1.5}
.ak-ok{font-size:.74rem;color:#11692f;margin:2px 0 0}
.ak-warn{font-size:.74rem;color:#8a4b00;margin:2px 0 0}
.ak-doc{font-size:.8rem;color:#1f2733;line-height:1.5;margin:0 0 6px}
.ak-doc b{color:#16202e}
.ak-doc.cited{border-left:3px solid #2563a8;padding-left:8px}
</style>""", unsafe_allow_html=True)

auth.require_login()
fresh.latest("i18n", "ui")
ui.topnav("Ask")
if not auth.can("can_manage_users"):
    st.error("Ask is for managers.")
    st.stop()


def _md5(obj) -> str:
    return hashlib.md5(json.dumps(obj, sort_keys=True, default=str).encode()).hexdigest()


def _d(iso) -> str:
    d = _dt.date.fromisoformat(iso)
    return f"{d:%b} {d.day}"


# ── the index: the Report's own count, built the Report's way ────────────────
# A page can't import another page, so this repeats pages/11_Report.py's
# _built: the same inputs into report_data.build, so the two pages can't
# disagree. The tokens are named without a leading "_" -- those arguments are
# the cache key (CLAUDE.md: a "_" argument is not hashed).
@st.cache_resource(max_entries=1, show_spinner="Indexing the synced sheet…")
def _index(sync_token, roster_token, names_token, _weeks, _ov, _fixes, _aliases):
    import roster_import as ri
    import staff_names
    days = rd.load_days(db)
    if not days:
        return None
    first, last = min(days), max(days)
    ahead = last
    for w in _weeks:
        try:
            ahead = max(ahead, (_dt.date.fromisoformat(w) + _dt.timedelta(days=6)).isoformat())
        except ValueError:
            pass
    roster, visiting = rd.roster_days(_weeks, _ov, first, ahead)
    directory = rd.Directory(list(roster), [a["label"] for a in staff_names.attendants()],
                             _aliases, _fixes, ri.NAME_ALIASES)
    roster = {n: {iso: v for iso, v in d.items() if iso <= last} for n, d in roster.items()}
    res = rd.build(days, roster, visiting, directory)
    res.update(first=first, last=last, names=directory.names,
               tabs={iso: d["tab"] for iso, d in days.items()})
    return ask_rag.Index(ask_log.Log(res, days))


def _claude_key():
    try:
        k = st.secrets.get("ANTHROPIC_API_KEY")
    except Exception:              # no secrets file on this machine
        k = None
    return k or os.environ.get("ANTHROPIC_API_KEY")


@st.cache_resource(max_entries=1)
def _client(key_hash):
    """One client per key: a new key in the secrets is a new hash, so a new client."""
    import anthropic
    return anthropic.Anthropic(api_key=_claude_key(), max_retries=1, timeout=60.0)


sync = db._load_key(rd.SYNC_KEY) or {}
fixes = db._load_key(rd.NAMES_KEY) or {}
try:
    import staff_names
    aliases = staff_names.aliases()
except Exception:
    aliases = {}
weeks = db.load_staff_weeks()
overrides = db.load_staff_overrides()
index = _index(f"{sync.get('at')}|{_md5(sync.get('months') or {})}",
               f"{getattr(db, '_WEEKS', {}).get('v')}|{len(weeks)}|{_md5(overrides)}",
               _md5([fixes, aliases]), weeks, overrides, fixes, aliases)

st.markdown("<p class='ak-h1'>Ask the inspection sheet</p>", unsafe_allow_html=True)
if index is None:
    st.info("Nothing has been synced from GC8 Inspections yet. Press Sync on the Report page.")
    st.stop()
log = index.log

key = _claude_key()
use_claude = False
if key:
    use_claude = st.toggle(
        "Answer with Claude", value=True, key="ak_claude",
        help="Claude reads your question, then writes the answer from the records retrieved for it and cites "
             "them. It is sent the question and those records: rooms, dates, and the housekeeper and RQS names "
             "on them. No guest data is synced, so none is sent.")
client = _client(hashlib.sha256(key.encode()).hexdigest()) if use_claude else None
st.markdown(
    f"<p class='ak-src'>{len(log.days)} tabs synced, {_d(log.first)} to {_d(log.last)} · "
    f"{len(index.docs):,} records indexed · answers "
    f"{'written by Claude from the records it retrieves' if use_claude else 'made from the retrieved records (Claude off)'}</p>",
    unsafe_allow_html=True)


# ── examples, made from the sheet itself so they always have an answer ───────
def _examples(lg) -> list:
    out = []
    last = lg.days.get(lg.last) or {}
    fc = next((r for r in last.get("rows", ()) if r[1] in ("FC", "DC") and r[3]), None)
    if fc:
        out.append(f"Who cleaned {fc[0]} on {_d(lg.last)}?")
    rqs = [p for p in lg.names if lg.people[p].get("role") == "rqs"]
    if rqs:
        out.append(f"How many rooms did {rqs[0].split()[0]} inspect last week?")
    out.append("Top 5 housekeepers last week")
    if fc:
        out.append(f"History of {fc[0]}")
    return out


def _queue(q):
    st.session_state["ak_pending"] = q


def _pick(i, choice):
    """A person picked from "which one?": the question again with their full name."""
    h = st.session_state["ak_hist"][i]
    typed = (h.get("person") or "").strip()
    q = h["q"]
    if typed and re.search(re.escape(typed), q, re.I):
        q = re.sub(re.escape(typed), choice, q, count=1, flags=re.I)
    else:
        q = f"{q} ({choice})"
    st.session_state["ak_pending"] = q


hist = st.session_state.setdefault("ak_hist", [])
examples = _examples(log)
cols = st.columns(len(examples) + 1, vertical_alignment="center")
for c, q in zip(cols, examples):
    c.button(q, key=f"ak_ex_{_md5(q)[:8]}", on_click=_queue, args=(q,), width="stretch")
if hist and cols[-1].button("Clear", key="ak_clear"):
    hist.clear()
    st.rerun()

q = st.chat_input("Ask about a room, a person or a period…", key="ak_in") or st.session_state.pop("ak_pending", None)
if q:
    with st.spinner("Retrieving records" + (" and asking Claude…" if use_claude else "…")):
        r = ask_rag.ask(index, q, clock.today(), use_claude=use_claude, client=client)
    p = r.plan
    hist.append({
        "q": q, "text": r.text, "choices": r.choices, "generated": r.generated, "ok": r.ok,
        "problems": r.problems, "cited": r.cited, "considered": r.considered, "notes": r.notes,
        "person": p.person if p else "",
        "sources": [{"title": d.title, "source": d.source, "text": d.text} for d in r.sources],
        "plan": (f"{'Claude' if p.by == 'claude' else 'rules'} · {p.intent}"
                 + (f" · {p.room}" if p.room else "") + (f" · {p.person}" if p.person else "")
                 + (f" · {_d(p.start)}" if p.start else "")
                 + (f" to {_d(p.end)}" if p.end and p.end != p.start else "")) if p else ""})

for i, h in enumerate(hist):
    with st.chat_message("user"):
        st.markdown(h["q"])
    with st.chat_message("assistant"):
        st.markdown(h["text"])
        if h["generated"]:
            if h["ok"]:
                st.markdown("<p class='ak-ok'>✓ Every number and name in this answer is in the records it cites.</p>",
                            unsafe_allow_html=True)
            else:
                st.markdown("<p class='ak-warn'>Check this answer against the records below: "
                            + html.escape("; ".join(h["problems"])) + ".</p>", unsafe_allow_html=True)
        if h["choices"]:
            bc = st.columns(min(len(h["choices"]), 4))
            for j, ch in enumerate(h["choices"]):
                bc[j % len(bc)].button(ch, key=f"ak_pick_{i}_{j}", on_click=_pick, args=(i, ch))
        if h["sources"]:
            with st.expander(f"Sources: {len(h['sources'])} records retrieved"
                             + (f", {len(h['cited'])} cited" if h["generated"] else "")):
                for n, s in enumerate(h["sources"], 1):
                    cls = "ak-doc cited" if n in h["cited"] else "ak-doc"
                    st.markdown(f"<p class='{cls}'><b>[{n}] {html.escape(s['title'])}</b> · "
                                f"{html.escape(s['source'])}<br>{html.escape(s['text'])}</p>",
                                unsafe_allow_html=True)
        meta = []
        if h["plan"]:
            meta.append(f"Read by {h['plan']}")
        meta += h["notes"]
        if meta:                                   # typed text goes in here: escape it
            st.markdown("<p class='ak-meta'>" + "<br>".join(html.escape(m) for m in meta) + "</p>",
                        unsafe_allow_html=True)
