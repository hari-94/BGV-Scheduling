"""The Ask page's RAG pipeline (ask_rag, Hari 5 Dec): the sheet becomes
documents, a question retrieves the ones that hold its answer, Claude answers
from them as cited search results, and an answer naming a number that isn't in
them is caught."""
import datetime as dt
import importlib.util
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import ask_rag  # noqa: E402
from test_ask_log import TODAY, tiny_log  # noqa: E402


class Index(unittest.TestCase):
    def setUp(self):
        self.index = ask_rag.Index(tiny_log())

    def test_every_kind_of_document(self):
        kinds = {d.kind for d in self.index.docs}
        self.assertEqual(kinds, {"row", "day", "summary", "ranking", "room"})
        row = next(d for d in self.index.docs if d.id == "row:2026-11-14:2307B:FC")
        self.assertIn("Cleaned by Rosa Delgado (typed \"Rosa D\")", row.text)
        self.assertIn("Inspected by Carmen Rivas", row.text)
        held = next(d for d in self.index.docs if d.id.startswith("row:2026-11-14:3101C"))
        self.assertIn("Not counted as an inspection: P/U model", held.text)

    def test_summaries_carry_the_reports_count(self):
        month = next(d for d in self.index.docs if d.kind == "summary" and "Rosa Delgado" in d.people
                     and d.start == "2026-11-14" and d.end == "2026-11-15" and d.title.startswith("Rosa Delgado · November"))
        self.assertIn("cleaned 2 rooms: 1 Full Clean and 1 Daily Service", month.text)


class Retrieval(unittest.TestCase):
    def setUp(self):
        self.index = ask_rag.Index(tiny_log())

    def ids(self, q):
        r = ask_rag.ask(self.index, q, TODAY)
        return r, [d.id for d in r.sources]

    def test_who_gets_the_row(self):
        r, ids = self.ids("Who cleaned 2307B on Nov 14?")
        self.assertEqual(ids[0], "row:2026-11-14:2307B:FC")

    def test_a_period_gets_its_own_summary_first(self):
        r, ids = self.ids("how many rooms did Rosa clean on Nov 14 to Nov 15")
        self.assertEqual(ids[0], "sum:Rosa Delgado:2026-11-14:2026-11-15")
        self.assertIn("cleaned 2 rooms", r.sources[0].text)

    def test_ranking_and_day(self):
        r, ids = self.ids("top housekeepers in November")
        self.assertTrue(ids[0].startswith("rank:hk::"))
        self.assertIn("1. Rosa Delgado 2", r.sources[0].text)
        r, ids = self.ids("which rooms did Rosa clean on Nov 15")
        self.assertEqual(ids[0], "day:Rosa Delgado:2026-11-15")

    def test_two_people_and_nobody_retrieve_nothing(self):
        r, ids = self.ids("How many rooms did Luis clean in November?")
        self.assertEqual((ids, r.choices), ([], ["Luis Ortiz", "Luis Paredes"]))
        r, ids = self.ids("How many rooms did Zelda clean in November?")
        self.assertEqual(ids, [])
        self.assertIn("Nobody", r.text)


class Check(unittest.TestCase):
    def test_a_number_not_in_the_records_is_caught(self):
        docs = ask_rag.Index(tiny_log()).docs[:1]
        self.assertEqual(ask_rag.check("Room 2307B was cleaned on Nov 14 [1]", docs), [])
        self.assertTrue(ask_rag.check("Rosa cleaned 12 rooms [1]", docs))


@unittest.skipUnless(importlib.util.find_spec("anthropic"), "anthropic is not installed")
class Generation(unittest.TestCase):
    """The request and the cited answer, through a transport that answers like the API."""

    def client(self, reply, status=200, plan=None):
        """Two calls a question: the plan (a structured output) and the answer."""
        import anthropic
        import httpx2
        self.sent = []

        def handler(request):
            body = json.loads(request.content)
            self.sent.append(body)
            self.headers = dict(request.headers)
            if "format" in (body.get("output_config") or {}):
                return httpx2.Response(200, json=self.reply([{"type": "text", "text": json.dumps(plan)}]))
            return httpx2.Response(status, json=reply)
        return anthropic.Anthropic(api_key="test", max_retries=0,
                                   http_client=anthropic.DefaultHttpxClient(transport=httpx2.MockTransport(handler)))

    @staticmethod
    def reply(text_blocks, stop="end_turn"):
        return {"id": "msg_1", "type": "message", "role": "assistant", "model": ask_rag.MODEL,
                "content": text_blocks, "stop_reason": stop, "stop_sequence": None,
                "usage": {"input_tokens": 1, "output_tokens": 1}}

    WHO = {"intent": "who", "room": "2307B", "person": "", "role": "hk", "job": "any",
           "start": "2026-11-14", "end": "2026-11-14", "top": 0, "fewest": False}
    COUNT = {"intent": "count", "room": "", "person": "Rosa", "role": "hk", "job": "any",
             "start": "2026-11-01", "end": "2026-11-30", "top": 0, "fewest": False}

    @staticmethod
    def cite(i, doc, text):
        return {"type": "search_result_location", "cited_text": text, "search_result_index": i,
                "source": doc.source, "title": doc.title, "start_block_index": 0, "end_block_index": 1}

    def test_records_go_as_cited_search_results_and_the_answer_comes_back_marked(self):
        index = ask_rag.Index(tiny_log())
        q = "Who cleaned 2307B on Nov 14?"
        docs = ask_rag.retrieve(index, q, ask_rag.ask_log.plan_rules(q, TODAY)).docs
        c = self.client(self.reply([
            {"type": "text", "text": "Rosa Delgado cleaned 2307B on Nov 14", "citations": [self.cite(0, docs[0], "Cleaned by Rosa Delgado")]},
            {"type": "text", "text": "."}]), plan=self.WHO)
        r = ask_rag.ask(index, q, TODAY, use_claude=True, client=c)
        self.assertEqual(r.plan.by, "claude")
        body = self.sent[-1]
        self.assertEqual(body["model"], ask_rag.MODEL)
        self.assertEqual(body["system"], ask_rag.SYSTEM)
        self.assertEqual(body["output_config"], {"effort": "low"})
        self.assertEqual(body["fallbacks"], "default")
        blocks = body["messages"][0]["content"]
        results = [b for b in blocks if b["type"] == "search_result"]
        self.assertEqual(len(results), len(docs))
        self.assertTrue(all(b["citations"] == {"enabled": True} for b in results))
        self.assertEqual(results[0]["content"][0]["text"], docs[0].text)
        self.assertEqual(blocks[-1], {"type": "text", "text": "Today is 2026-12-05.\n\nQuestion: " + q})
        self.assertTrue(r.generated)
        self.assertEqual((r.text, r.cited, r.ok), ("Rosa Delgado cleaned 2307B on Nov 14 [1].", [1], True))

    def test_an_invented_number_is_flagged(self):
        index = ask_rag.Index(tiny_log())
        c = self.client(self.reply([{"type": "text", "text": "Rosa Delgado cleaned 40 rooms in November."}]),
                        plan=self.COUNT)
        r = ask_rag.ask(index, "how many rooms did Rosa clean in November", TODAY, use_claude=True, client=c)
        self.assertFalse(r.ok)
        self.assertIn("the number 40 is not in the records", r.problems)

    def test_a_refusal_keeps_the_records_answer(self):
        index = ask_rag.Index(tiny_log())
        c = self.client(self.reply([], stop="refusal"), plan=self.WHO)
        r = ask_rag.ask(index, "Who cleaned 2307B on Nov 14?", TODAY, use_claude=True, client=c)
        self.assertFalse(r.generated)
        self.assertIn("Rosa Delgado", r.text)
        self.assertTrue(any("declined" in n for n in r.notes))


if __name__ == "__main__":
    unittest.main()
