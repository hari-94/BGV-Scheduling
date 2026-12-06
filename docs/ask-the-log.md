# Ask — RAG over GC8 Inspections

The **Ask** page (`pages/15_Ask.py`, managers only, like the Report) answers
questions about the synced inspection sheet in plain words:

- *Who cleaned 2307B on Nov 14?*
- *History of 2307B in October*
- *How many rooms did Carmen inspect in November?*
- *Top 5 housekeepers last week*
- *Which rooms did Rosa clean on Nov 14?*

Under each answer it shows the records the answer was written from, numbered and
cited.

## The pipeline (`ask_rag.py`, no Streamlit)

```
synced tabs ──> index ──> retrieve ──> generate ──> check ──> answer + sources
                7,004      filters +     Claude, the     every number
                records    BM25, top 8   records as      and name must
                (demo)                   cited search    be in the
                                         results         records
```

1. **Index.** The synced sheet becomes documents a person could read:
   - one per room on a tab: who cleaned it and who inspected it, as typed and as matched
   - one per person per day with work
   - for every week and month, a summary per person and a ranking per job

   The counts in the summaries and rankings come from `report_data.tally`, the
   Report's own. A question about a total retrieves the total; no model adds up
   rows.
2. **Retrieve.** `ask_log`'s planner reads the question into filters: room,
   person, dates and job. By rules, or by Claude as a structured output when a
   key is set. Documents that fit the filters are ranked by BM25 on the question's
   words, the kind of document the question needs first, and the best 8 are kept.
   Totals and rankings are only taken for periods inside the one asked. A period
   that isn't a whole week or month gets its summary made on the spot, from the
   same tally. When two people fit a name, nothing is retrieved and the page asks
   which one. When nobody fits, nothing is retrieved either.
3. **Generate.** Claude (`claude-opus-5-5`, `effort: low`, refusal fallback on)
   answers from those documents only. They go in as `search_result` blocks with
   citations on, so each sentence comes back pointing at the records it used; the
   page marks them [1], [2]. The instructions tell it to take totals from the
   "Report counts" records and never add up rows itself.
4. **Check.** Every number and every person in the answer must be in the
   documents it was given. If not, the page says what isn't there.

**Without a key** steps 1, 2 and 4 still run. The answer is then made from the
retrieved records' counts (`ask_log.answer`).

**What Claude is sent:** the question and the retrieved records. Those are
rooms, dates, the housekeeper and RQS names on them, and their counts. The 4 PM
sync keeps no guest column, so no guest data can be sent.

**Why keyword retrieval and not embeddings.** The records are room codes, names
and dates. An embedding puts 2307B next to 2307C and Nov 14 next to Nov 15. Exact
filters plus BM25 find the right record every time, and need no extra service
or model on the Streamlit host.

## How well it works

`python tools/ask_eval/run_eval.py --rag` builds a made-up resort's workbook
with the real sheet's layout and quirks (`make_demo_log.py`: one tab a day,
header labels that change, names typed six ways with typos, shared rooms,
trainees, repeated rows). It runs it through `read_workbook`, the Report's
`Directory` and `build`, then indexes it. The true answers come from the
generator, never from the app. Nothing real is used.

| | result |
|---|---|
| Sheet read | 61 tabs, 4,920 room rows; 8,383 of 8,383 typed names matched to a person |
| Index | 7,004 documents built in 0.1 s |
| Retrieval: the records holding the answer among the 8 handed to Claude | 79 / 79 questions (54 tuned, 25 worded differently) |
| Answers made from the records, no model | 79 / 79 |
| Claude's cited answers | not scored yet: `run_eval.py --rag --claude` with a key |

The 25 differently worded questions were 20 / 25 for the rules planner on its
first run. The misses were phrasings ("check outs did Teresa *finish*",
"*everyone* ranked by"). The general fixes they led to took it to 25 / 25.

## Found on the way: names typed initial-first

`report_data.is_name` wants a first word of two letters or more, so a cell typed
"A. Bustos" is read as nobody. On the demo sheet that left whole days of
inspections uncounted, in the Report and in Ask alike. The team's usual habits
("Danny R.", "Castor", "Ana Casia") are read fine.
