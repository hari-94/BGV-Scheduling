"""The Daily Report chat: the 4:15 PM figures, and the loop's once-a-day send."""
import datetime as _dt
import os
import sys
import unittest
from unittest import mock

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import clock  # noqa: E402
import daily_report as dr  # noqa: E402


def rec(room, hk="", rqs="", service="Full Clean", dur=None, wait=None, together=False, done=True,
        inspected=True, held="", start=(9, 0)):
    t = clock.now().replace(hour=start[0], minute=start[1], second=0, microsecond=0)
    std = 0 if "Dust" in service else 120
    return {"date": "2026-12-02", "room": room, "hk": hk, "rqs": rqs, "status": "", "service": service,
            "std": std, "start": t if dur is not None else None, "done": t if done else None,
            "inspected": t if inspected else None, "dur": dur, "wait": wait, "waiting": None,
            "together": together, "left_open": False, "no_done": False, "held": held}


class Figures(unittest.TestCase):
    def setUp(self):
        self.recs = [
            rec("1426A", hk="Ana H", rqs="Bryan M", dur=120, wait=30),
            rec("1426B", hk="Ana H", rqs="Bryan M", dur=60, wait=90),
            rec("1224F", hk="Ana H", rqs="Bryan M", dur=1, wait=10, together=True),
            rec("3241A", hk="Edward C", rqs="", service="Dust n Vac", dur=0),   # RQS 2's round
            rec("3251F", hk="Edward C", rqs="Edward C", service="Full Clean (IH)", dur=2, wait=5),
            rec("2336G", hk="Senia F", rqs="Bryan M", dur=72, held="P/U model"),  # not an inspection
            rec("2210A", hk="Luis U", service="Daily Service", dur=30, start=(11, 5)),
            rec("2210B", hk="Luis U", service="Daily Service", dur=25, start=(10, 45)),
            rec("1110A", hk="Luis U", service="Dust n Vac", dur=0, start=(10, 40)),
        ]

    def test_rqs_average_and_longest(self):
        rows = {r["name"]: r for r in dr.rqs_rows(self.recs)}
        self.assertEqual(rows["Bryan M"]["inspected"], 3)
        self.assertAlmostEqual(rows["Bryan M"]["avg"], (30 + 90 + 10) / 3)
        self.assertEqual(rows["Bryan M"]["longest"], (90, "1426B"))

    def test_housekeepers_leave_out_rqs_and_marked_together(self):
        rows = {r["name"]: r for r in dr.hk_rows(self.recs)}
        self.assertNotIn("Edward C", rows)                    # an RQS today, not a housekeeper
        self.assertNotIn("Senia F", rows)                     # their only room is a P/U model
        self.assertEqual(rows["Ana H"]["done"], 3)
        self.assertEqual(rows["Ana H"]["services"], [("FC", 3)])
        self.assertEqual((rows["Ana H"]["together"], rows["Ana H"]["judged"]), (1, 3))   # 1224F
        self.assertFalse(rows["Ana H"]["late"])
        lu = rows["Luis U"]
        self.assertEqual(lu["services"], [("DS", 2), ("DV", 1)])
        self.assertEqual(lu["judged"], 2)                     # Dust n Vac has no minutes to judge
        self.assertEqual(f"{lu['first']:%H:%M}", "10:40")     # the earliest start, whatever service
        self.assertTrue(lu["late"])

    def test_grades(self):
        g = lambda v: dr.grade(v, dr.WAIT_STEPS)
        self.assertEqual([g(30), g(31), g(45), g(60), g(61), g(None)], [0, 1, 1, 2, 3, None])
        o = lambda v: dr.grade(v, dr.OFF_STEPS)
        self.assertEqual([o(0), o(0.1), o(0.25), o(1 / 3), o(0.5), o(0.6)], [0, 1, 1, 2, 2, 3])

    def test_card_is_two_short_tables(self):
        card = dr.evening_card(_dt.date(2026, 12, 2), self.recs)
        text = str(card)
        self.assertIn("🔍 RQS", text)
        self.assertIn("🧹 Housekeepers", text)
        self.assertNotIn("1224F", text)                       # no room lists
        self.assertIn("🟠 Ana H", text)                       # 1 of 3 marked at the same time
        self.assertIn("'1/3'", text)
        self.assertIn("🟡 Bryan M", text)                     # 43 min average wait
        self.assertIn("**3** · FC", text)                     # one service: no count again
        self.assertIn("**3** · DS 2, DV 1", text)
        self.assertIn("⏰ 10:40", text)                       # Luis U's late start, in red
        names = [c["text"] for row in card["body"] if row["type"] == "ColumnSet"
                 for c in row["columns"][0]["items"] if c["text"][:1] in "🟢🟡🟠🔴⚪"]
        self.assertEqual(names, ["🟢 Edward C", "🟡 Bryan M", "🟢 Luis U", "🟠 Ana H"])  # good to bad
        tiles = [c["items"][0] for row in card["body"][1:3] for c in row["columns"]]
        self.assertTrue(all(t["wrap"] and " " not in t["text"] for t in tiles))   # bare numbers
        late = [c for row in card["body"] if row["type"] == "ColumnSet"
                for col in row["columns"] for c in col["items"] if "Luis U" in c["text"]]
        self.assertEqual(late[0].get("color"), "Attention")


class Tick(unittest.TestCase):
    def run_at(self, hh, mm, stored, done=None):
        now = clock.now().replace(hour=hh, minute=mm, second=0, microsecond=0)
        sends = []

        def send(kind, day, log=print):
            sends.append(kind)
            return {"status": "sent"}
        with mock.patch("db._load_key", return_value=stored), mock.patch("db._upsert_key"), \
                mock.patch.object(dr, "send", side_effect=send):
            out = dr.tick(dict(done or {}), now=now, log=lambda *a: None)
        return sends, out

    def test_nothing_before_eight(self):
        self.assertEqual(self.run_at(7, 59, {})[0], [])

    def test_morning_at_eight_once(self):
        sends, done = self.run_at(8, 0, {})
        self.assertEqual(sends, ["morning"])
        self.assertEqual(self.run_at(8, 1, {}, done)[0], [])            # the agent remembers

    def test_already_sent_by_hand_is_not_sent_again(self):
        today = str(clock.today())
        stored = {"date": today, "evening": {"status": "sent", "at": clock.stamp()}}
        sends, _ = self.run_at(16, 20, dict(stored, morning={"status": "sent"}))
        self.assertEqual(sends, [])

    def test_gives_up_two_hours_late(self):
        with mock.patch.object(dr, "_record") as rec_:
            sends, done = self.run_at(10, 30, {})
        self.assertEqual(sends, [])
        self.assertEqual(rec_.call_args[0][2]["status"], "gave up")


if __name__ == "__main__":
    unittest.main()
