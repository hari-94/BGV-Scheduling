# Ask — questions about GC8 Inspections in plain words

Built 5 Dec 2026 on the `ask-the-log` branch. Not merged: merging changes
`requirements.txt`, which restarts the Cloud app.

## What it does

A manager types a question on the **Ask** page (`pages/15_Ask.py`, managers only,
like the Report) and gets a sentence back, with the rows it counted and the sheet
tab each one came from:

- *Who cleaned 2307B on Nov 14?* — the housekeeper and the RQS, and the two cells
  as the team typed them.
- *History of 2307B in October* — every tab the room is on.
- *How many rooms did Carmen inspect in November?* — the Report's own number.
- *Top 5 housekeepers last week* — a ranking, ties sharing a rank.
- *Which rooms did Rosa clean on Nov 14?*

When two people fit a name ("Luis"), it asks which one, with a button for each.
It never guesses. Guests, pay and the future are turned away.

## How a question becomes an answer (`ask_log.py`, no Streamlit)

1. **Plan.** The question becomes a `Plan`: intent, room, the person as typed,
   dates, job. `plan_rules` does it with patterns and always works.
   `plan_claude` asks Claude for the same plan as a structured output (Pydantic
   schema, `effort: low`, refusal fallback on) when `ANTHROPIC_API_KEY` is in the
   secrets. If the call fails or is refused, the rules read the question instead.
2. **Person.** The typed name is matched to the people the Report counts
   (`resolve`: first name, surname, initial, one typo).
3. **Answer.** Counted from `report_data.build`'s result through
   `report_data.tally`, the same path the Report takes, so the two pages cannot
   disagree. Rooms and cells come from the synced days themselves.

**What Claude is sent.** The fixed instructions, today's date, the first and
last synced dates, and the question. Not the sheet and not a single name from it.
`tests/test_ask_log.py` checks the request as it would go out.

**What it can't answer.** Notes. The 4 PM sync keeps room, job, the housekeeper
and RQS cells and why a room is held, not the Notes column.

## How well it works

`python tools/ask_eval/run_eval.py` builds a made-up resort's workbook with the
real sheet's layout and quirks (`make_demo_log.py`: one tab a day, header labels
that change, names typed six ways with typos, shared rooms, trainees, repeated
rows). It runs it through `read_workbook`, the Report's `Directory` and `build`,
then asks questions whose true answers come from the generator, not from the app.
Nothing real is used.

| | result |
|---|---|
| Sheet read | 61 tabs, 4,920 room rows; 8,383 of 8,383 typed names matched to a person |
| Rules planner, the 54 questions it was tuned on | 54 / 54 |
| Rules planner, 25 questions worded differently, first run | 20 / 25 (80%) |
| The same 25 after fixing what they exposed | 25 / 25 |
| Claude planner | not scored yet: `run_eval.py --claude` with a key |

The held-out misses were phrasings: "check outs did Teresa *finish*", "*everyone*
ranked by", "*Lucia's* rooms", chit-chat. Reading those is what the Claude planner
is for.

## Found on the way: names typed initial-first

`report_data.is_name` wants a first word of two letters or more, so a cell typed
"A. Bustos" is read as nobody. On the demo sheet that left whole days of
inspections uncounted, in the Report and in Ask alike. The team's usual habits
("Danny R.", "Castor", "Ana Casia") are read fine. If anyone types initial-first,
those rooms are missing from the Report today.
