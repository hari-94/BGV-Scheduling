"""The Ask page's engine (ask_log, Hari 5 Dec): a question becomes a plan, a
typed name one person, and the answer comes from the Report's own count. And
Claude, when it reads the question, is sent the question -- never the sheet."""
import datetime as dt
import importlib.util
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import ask_log as al  # noqa: E402

TODAY = dt.date(2026, 12, 5)
NAMES = ["Carmen Rivas", "Luis Ortiz", "Luis Paredes", "Rosa Delgado"]


def tiny_log():
    """Two tabs. 3101C is a P/U model: on the sheet, in nobody's count."""
    days = {
        "2026-11-14": {"tab": "Nov 14", "rows": [
            ["2307B", "FC", "Rosa D", "Carmen", ""],
            ["1204A", "DS", "Luis O", "", ""],
            ["3101C", "FC", "Luis P", "Carmen", "P/U model"]]},
        "2026-11-15": {"tab": "Nov 15", "rows": [["2307B", "DS", "rosa", "", ""]]},
    }
    res = {
        "people": {"Rosa Delgado": {"role": "hk"}, "Luis Ortiz": {"role": "hk"},
                   "Luis Paredes": {"role": "hk"}, "Carmen Rivas": {"role": "rqs"}},
        "days": {"Rosa Delgado": {"2026-11-14": {"fc": ["2307B"]}, "2026-11-15": {"ds": ["2307B"]}},
                 "Luis Ortiz": {"2026-11-14": {"ds": ["1204A"]}},
                 "Luis Paredes": {},
                 "Carmen Rivas": {"2026-11-14": {"in": ["2307B"]}}},
        "first": "2026-11-14", "last": "2026-11-15",
    }
    return al.Log(res, days)


class Names(unittest.TestCase):
    def test_typed_forms(self):
        for typed in ("rosa", "Rosa D.", "Rosa D", "Delgado", "rosa delgado", "Rsoa", "R. Delgado"):
            self.assertEqual(al.resolve(typed, NAMES), ["Rosa Delgado"], typed)

    def test_two_people_fit_both_returned(self):
        self.assertEqual(al.resolve("Luis", NAMES), ["Luis Ortiz", "Luis Paredes"])
        self.assertEqual(al.resolve("Luis P", NAMES), ["Luis Paredes"])

    def test_nobody(self):
        self.assertEqual(al.resolve("Zelda", NAMES), [])
        self.assertEqual(al.resolve_loose("rosa finish", NAMES), ["Rosa Delgado"])


class Dates(unittest.TestCase):
    def test_single_days(self):
        nov14 = dt.date(2026, 11, 14)
        for q in ("who cleaned 2307B on Nov 14", "2307B 11/14", "14th of November", "november 14th?"):
            self.assertEqual(al.find_dates(q, TODAY), [nov14], q)
        self.assertEqual(al.find_dates("yesterday", TODAY), [dt.date(2026, 12, 4)])
        # the sheet holds days gone by: Dec 20 is last year's
        self.assertEqual(al.find_dates("Dec 20", TODAY), [dt.date(2025, 12, 20)])

    def test_periods(self):
        self.assertEqual(al.find_period("last week", TODAY), (dt.date(2026, 11, 23), dt.date(2026, 11, 29)))
        self.assertEqual(al.find_period("in October", TODAY), (dt.date(2026, 10, 1), dt.date(2026, 10, 31)))
        self.assertEqual(al.find_period("since Nov 20", TODAY), (dt.date(2026, 11, 20), TODAY))
        self.assertEqual(al.find_period("last 7 days", TODAY), (dt.date(2026, 11, 29), TODAY))


class Plans(unittest.TestCase):
    def plan(self, q):
        return al.plan_rules(q, TODAY)

    def test_intents(self):
        cases = {
            "Who cleaned 2307B on Nov 14?": "who",
            "history of 2307B in November": "room",
            "How many rooms did Carmen inspect in November?": "count",
            "Top 3 inspectors last week": "top",
            "Which rooms did Rosa D clean on Nov 14?": "day",
            "What is the guest's phone number in 2104A?": "help",
            "Who will clean 1203A tomorrow?": "help",
            "What's the weather like?": "help",
        }
        for q, intent in cases.items():
            self.assertEqual(self.plan(q).intent, intent, q)

    def test_fields(self):
        p = self.plan("How many dust n vac rooms did Iris inspect between Nov 3 and Nov 9?")
        self.assertEqual((p.person, p.role, p.job, p.start, p.end), ("Iris", "rqs", "dv", "2026-11-03", "2026-11-09"))
        p = self.plan("top 5 housekeepers by full cleans in October")
        self.assertEqual((p.role, p.job, p.top, p.start, p.end), ("hk", "fc", 5, "2026-10-01", "2026-10-31"))
        self.assertEqual(self.plan("List Lucia's rooms on Oct 20").person, "Lucia")


class Answers(unittest.TestCase):
    def setUp(self):
        self.log = tiny_log()

    def test_who_cleaned_and_inspected(self):
        a = al.ask(self.log, "Who cleaned 2307B on Nov 14?", TODAY)
        self.assertEqual(a.facts, {"date": "2026-11-14", "cleaned_by": ["Rosa Delgado"], "inspected_by": ["Carmen Rivas"]})
        self.assertEqual(a.cites, ["Nov 14 · 2307B"])

    def test_latest_day_when_no_date(self):
        self.assertEqual(al.ask(self.log, "who did 2307B", TODAY).facts["date"], "2026-11-15")

    def test_held_room_is_not_an_inspection(self):
        a = al.ask(self.log, "who inspected 3101C on Nov 14", TODAY)
        self.assertIn("not counted as an inspection (P/U model)", a.text)

    def test_count_is_the_reports(self):
        a = al.ask(self.log, "how many rooms did Rosa clean in November", TODAY)
        self.assertEqual((a.facts["person"], a.facts["count"]), ("Rosa Delgado", 2))
        a = al.ask(self.log, "how many rooms did Carmen inspect in November", TODAY)
        self.assertEqual(a.facts["count"], 1)       # 3101C, the P/U model, isn't one

    def test_two_people_is_a_question_back(self):
        a = al.ask(self.log, "How many rooms did Luis clean in November?", TODAY)
        self.assertEqual(a.choices, ["Luis Ortiz", "Luis Paredes"])
        self.assertEqual(a.facts, {})

    def test_top_and_day_and_history(self):
        a = al.ask(self.log, "top housekeepers in November", TODAY)
        self.assertEqual(a.facts["ranking"][:2], [("Rosa Delgado", 2), ("Luis Ortiz", 1)])
        a = al.ask(self.log, "which rooms did Rosa clean on Nov 14", TODAY)
        self.assertEqual(a.facts["rooms"], ["2307B"])
        a = al.ask(self.log, "history of 2307B", TODAY)
        self.assertEqual(a.facts["dates"], ["2026-11-14", "2026-11-15"])

    def test_period_with_no_tab(self):
        a = al.ask(self.log, "how many rooms did rosa clean yesterday", TODAY)
        self.assertEqual(a.facts["count"], 0)
        self.assertIn("No tab is synced", a.text)


@unittest.skipUnless(importlib.util.find_spec("anthropic"), "anthropic is not installed")
class Claude(unittest.TestCase):
    """The request is checked as sent, through a transport that answers like the API."""

    def client(self, reply, status=200):
        import anthropic
        import httpx2
        self.sent = []

        def handler(request):
            self.sent.append(json.loads(request.content))
            self.headers = dict(request.headers)
            return httpx2.Response(status, json=reply)
        return anthropic.Anthropic(api_key="test", max_retries=0,
                                   http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))

    @staticmethod
    def message(plan=None, stop="end_turn"):
        content = [{"type": "text", "text": json.dumps(plan)}] if plan else []
        return {"id": "msg_1", "type": "message", "role": "assistant", "model": al.CLAUDE_MODEL,
                "content": content, "stop_reason": stop, "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1}}

    PLAN = {"intent": "count", "room": "", "person": "carmen", "role": "rqs", "job": "any",
            "start": "2026-11-01", "end": "2026-11-30", "top": 0, "fewest": False}

    def test_request_carries_the_question_and_nothing_from_the_sheet(self):
        log = tiny_log()
        c = self.client(self.message(self.PLAN))
        a = al.ask(log, "how many rooms did carmen inspect in november", TODAY, use_claude=True, client=c)
        body = self.sent[0]
        self.assertEqual(body["model"], al.CLAUDE_MODEL)
        self.assertEqual(body["output_config"]["effort"], "low")
        self.assertEqual(body["output_config"]["format"]["type"], "json_schema")
        self.assertEqual(body["fallbacks"], "default")
        self.assertIn("server-side-fallback-2026-07-01", self.headers.get("anthropic-beta", ""))
        # The instructions are fixed text, the same for every question; the one
        # message is the question with today's date and the synced range.
        self.assertEqual(body["system"], al._SYSTEM)
        self.assertEqual(body["messages"], [{"role": "user", "content":
                         "Today is 2026-12-05. The log covers 2026-11-14 to 2026-11-15.\n\n"
                         "Question: how many rooms did carmen inspect in november"}])
        sent = json.dumps({k: v for k, v in body.items() if k != "system"})
        for private in ("Rosa", "Delgado", "Paredes", "2307B", "1204A", "3101C", "P/U"):
            self.assertNotIn(private, sent, private)
        self.assertEqual((a.plan.by, a.facts["person"], a.facts["count"]), ("claude", "Carmen Rivas", 1))

    def test_refusal_falls_back_to_rules(self):
        c = self.client(self.message(stop="refusal"))
        p, note = al.plan("who cleaned 2307B on Nov 14", TODAY, use_claude=True, client=c)
        self.assertEqual((p.by, p.intent, p.room), ("rules", "who", "2307B"))
        self.assertIn("declined", note)

    def test_a_refused_key_falls_back_to_rules(self):
        c = self.client({"type": "error", "error": {"type": "authentication_error", "message": "bad key"}}, 401)
        p, note = al.plan("who cleaned 2307B on Nov 14", TODAY, use_claude=True, client=c)
        self.assertEqual(p.by, "rules")
        self.assertIn("key was refused", note)

    def test_a_room_that_isnt_one_is_dropped(self):
        c = self.client(self.message({**self.PLAN, "intent": "who", "room": "9999Z", "person": ""}))
        p, _ = al.plan("who cleaned 9999Z", TODAY, use_claude=True, client=c)
        self.assertEqual((p.by, p.room), ("claude", ""))


if __name__ == "__main__":
    unittest.main()
