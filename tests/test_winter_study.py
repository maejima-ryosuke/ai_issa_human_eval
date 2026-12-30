import json
import sqlite3
import tempfile
import unittest
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

from issa.adapters import experiment_budget as b
from issa.adapters.experiment_client import ExperimentClient
from issa.application import study_protocol as protocol
from issa.domain import study
from issa.experiments import trials as run
from issa.experiments import winter_study as w


class BudgetTests(unittest.TestCase):
    def test_restart_and_shared_limit(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.sqlite"
            b.init(path, b.CAP - b.bound(5000))
            with self.assertRaises(FileExistsError):
                b.init(path, b.PRIOR)
            with closing(b.connect(path)) as d, closing(b.connect(path)) as other:
                b.reserve(d, "one", "job", b.bound(5000))
                with self.assertRaises(b.BudgetStop):
                    b.reserve(other, "two", "job", 1)
                b.settle(d, "one", 1000)
                with self.assertRaises(b.BudgetStop):
                    b.reserve(other, "one", "job", 1)
            with closing(b.connect(path)) as d:
                with self.assertRaises(b.BudgetStop):
                    b.reserve(d, "three", "job", b.bound(5000))
                self.assertEqual(b.balance(d)["available"], b.bound(5000) - 1000)

    def test_mock_transport_no_send_after_cap(self):
        with tempfile.TemporaryDirectory() as tmp, patch("openai.OpenAI") as sdk:
            path = Path(tmp) / "db"
            b.init(path, b.CAP - b.bound(2000))
            create = sdk.return_value.__enter__.return_value.responses.create
            create.return_value = SimpleNamespace(
                id="mock",
                model=b.MODEL,
                output_text="ok",
                usage=SimpleNamespace(input_tokens=10, output_tokens=3, total_tokens=13),
            )
            opts = dict(max_output_tokens=2000)
            text, info = b.live_request(path, "1", "mock", "", opts)
            self.assertEqual(text, "ok")
            self.assertEqual(info["estimated_cost_usd"], 0.00022)
            with self.assertRaises(b.BudgetStop):
                b.live_request(path, "2", "mock", "", opts)
            self.assertEqual(create.call_count, 1)
            self.assertEqual(sdk.call_args.kwargs["max_retries"], 0)

    def test_timeout_freezes_all_sends(self):
        with tempfile.TemporaryDirectory() as tmp, patch("openai.OpenAI") as sdk:
            path = Path(tmp) / "db"
            b.init(path, b.PRIOR)
            create = sdk.return_value.__enter__.return_value.responses.create
            create.side_effect = TimeoutError
            with self.assertRaises(TimeoutError):
                b.live_request(path, "1", "mock", "", dict(max_output_tokens=3000))
            with self.assertRaises(b.BudgetStop):
                b.live_request(path, "2", "mock", "", dict(max_output_tokens=2000))
            self.assertEqual(create.call_count, 1)
            with closing(b.connect(path)) as d:
                self.assertEqual(b.balance(d)["pending"], 1)

    def test_missing_usage(self):
        with self.assertRaises(b.BudgetStop):
            b.conservative_cost(
                SimpleNamespace(input_tokens=0, output_tokens=0, total_tokens=0), 2000
            )
        with self.assertRaises(b.BudgetStop):
            b.bound(5001)


class ProtocolTests(unittest.TestCase):
    def test_unique_numbers_and_blinding(self):
        fake = MagicMock()
        fake.generate_text.side_effect = ["[1,1,2,3,4]", "[0,1,2,3,4]", "[1,2,3,4,40]"]
        rows = [dict(agent_id="A01", stage="S19", haiku="架空句") for _ in range(40)]
        protocol.select(fake, "雪", rows, "blind")
        self.assertEqual(sum(c["selected"] for c in rows), 5)
        self.assertEqual(sum(c["rank"] == "特選" for c in rows), 1)
        prompt = fake.generate_text.call_args.args[0]
        self.assertNotIn("A01", prompt)
        self.assertNotIn("S19", prompt)

    def test_inputs(self):
        with closing(sqlite3.connect(":memory:")) as db:
            client = ExperimentClient(db, SimpleNamespace(live=False, max_calls=0))
            initial = run.initialize(client, 100)
            item = protocol.play_round(client, initial, "霜", "100/P4/1", True)
            rec = item["record"]
            winners = {c["agent_id"] for c in rec["candidates"] if c["selected"]}
            self.assertEqual(set(item["requested"]), set(initial) - winners)
            for a in winners:
                self.assertEqual(initial[a], item["after"][a])
            prompts = [protocol.update_prompt(a, "A01", rec) for a in study.ARMS]
            for p in prompts:
                for c in item["hidden"]:
                    self.assertNotIn(c["haiku"], p)
            p0, p2, p3, p4 = [json.loads(p.splitlines()[-1]) for p in prompts]
            self.assertEqual(p0, p4)
            self.assertEqual(p0["results"], p2["results"])
            self.assertEqual(len(p0["policies"]), 10)
            self.assertEqual(list(p2["policies"]), ["A01"])
            for row in p3["results"]:
                self.assertEqual(len(row) == 3, row[0] == "A01" or row[1] != "落選")

    def test_statistics(self):
        self.assertEqual(
            study.sign_test([1] * 10 + [-1] * 2 + [None, 0])["two_sided_p"], 0.03857421875
        )
        self.assertIsNone(study.sign_test([None, 0])["two_sided_p"])
        self.assertEqual(study.choose([]), [])
        self.assertFalse(set(run.THEMES) & set(study.HELDOUT))

    def test_pilot_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            args = ["--out", folder, "--stage", "pilot"]
            w.main(args)
            with patch.object(protocol, "play_round", side_effect=AssertionError):
                w.main(args)
            with closing(sqlite3.connect(Path(folder) / "state.sqlite")) as db:
                self.assertEqual(db.execute("select count(*) from rounds").fetchone()[0], 60)
