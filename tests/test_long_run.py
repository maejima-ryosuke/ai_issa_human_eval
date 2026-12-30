import csv
import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from issa.experiments import trials as run


class PilotTest(unittest.TestCase):
    def test_keep_duplicates(self):
        from issa.application.haiku_generation import parse_haiku

        batch = ["梅の一輪"] * 5
        for raw in ("\n".join(batch), json.dumps(batch)):
            self.assertEqual(parse_haiku(raw, allow_duplicates=True), batch)
            self.assertEqual(parse_haiku(raw), batch[:1])
        with tempfile.TemporaryDirectory() as folder:
            with patch.object(
                run, "generate_haiku", side_effect=lambda *a, **kw: batch.copy()
            ) as gen:
                run.main(["--rounds", "2", "--out", folder, "--arms", "fixed"])
                self.assertEqual(gen.call_count, 20)
            with (Path(folder) / "duplicates-42.csv").open(encoding="utf-8-sig") as f:
                rows = list(csv.DictReader(f))
                for r in rows:
                    self.assertEqual(
                        [r[k] for k in ("extra", "within_agent", "across_agents", "exposed")],
                        ["49", "40", "9", "10"],
                    )
                self.assertEqual(rows[1]["prior_round"], "50")

    def test_trend(self):
        self.assertEqual(len(set(run.THEMES)), 200)
        self.assertIsNone(run.trend([0, 0]))
        self.assertAlmostEqual(run.trend([0, 1, 2]), 1)
        self.assertAlmostEqual(run.trend([1, 1, 0]), -0.8660254)

    def test_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            out = Path(folder)
            args = ["--rounds", "4", "--out", folder, "--arms", "fixed", "every", "once"]
            original = run.play

            def stop(*a):
                if a[5] == "42/every/3":
                    raise InterruptedError
                return original(*a)

            with patch.object(run, "play", stop), self.assertRaises(InterruptedError):
                run.main(args)
            run.main(args)
            with sqlite3.connect(out / "state.sqlite") as db:
                rows = {k: json.loads(v) for k, v in db.execute("SELECT * FROM rounds")}
                count = db.execute("SELECT count(*) FROM calls").fetchone()
            db.close()
            self.assertEqual(len(rows), 12)
            self.assertEqual(rows["42/fixed/1"]["record"], rows["42/every/1"]["record"])
            self.assertEqual(len(set(rows["42/fixed/1"]["after"].values())), 10)
            self.assertEqual(rows["42/once/2"]["record"], rows["42/every/2"]["record"])
            for arm in ("fixed", "every", "once"):
                visible, hidden = set(), set()
                for n in range(1, 5):
                    item = rows[f"42/{arm}/{n}"]
                    rec = item["record"]
                    self.assertEqual(rec["theme"], rows[f"42/fixed/{n}"]["record"]["theme"])
                    visible.update(c["haiku"] for c in rec["candidates"])
                    hidden.update(c["haiku"] for c in item["hidden"])
                    before = {p["agent_id"]: p["strategy_text"] for p in rec["agent_strategies"]}
                    if n > 1:
                        self.assertEqual(before, rows[f"42/{arm}/{n - 1}"]["after"])
                    self.assertEqual(
                        before != item["after"],
                        n < 4 and (arm == "every" or arm == "once" and n == 1),
                    )
                self.assertTrue(visible.isdisjoint(hidden))
                self.assertEqual((len(visible), len(hidden)), (160, 40))
            trace = out / "trace-42.csv"
            first = trace.read_bytes()
            with trace.open(encoding="utf-8-sig") as f:
                self.assertEqual(
                    sorted(set(int(r["position"]) for r in csv.DictReader(f))), list(range(1, 91))
                )
            with patch.object(run, "play", side_effect=AssertionError):
                run.main(args)
            self.assertEqual(first, trace.read_bytes())
            with sqlite3.connect(out / "state.sqlite") as db:
                self.assertEqual(count, db.execute("SELECT count(*) FROM calls").fetchone())
            db.close()
            with self.assertRaises(SystemExit):
                run.main(args + ["--history", "1"])

    def test_no_unbounded_live(self):
        with self.assertRaises(SystemExit):
            run.main(["--live", "--model", "example"])


if __name__ == "__main__":
    unittest.main()
