"""Read-only audit of winter study data plus a mock-only stress test of the spending guard."""

import json
import sqlite3
import sys
from collections import Counter, defaultdict
from contextlib import closing
from pathlib import Path

from issa.adapters import experiment_budget as money
from issa.adapters.files import read
from issa.domain.strategy_config import POET_IDS
from issa.domain.study import HELDOUT, PLAN, RANKS
from issa.experiments.validation import audit, require


def validate_votes(entries):
    require(Counter(c["rank"] for c in entries) == dict(zip(RANKS, (1, 4, 35))), "rank counts")
    require(sorted(int(c["presentation_no"]) for c in entries) == list(range(1, 41)), "positions")
    require(len({c["id"] for c in entries}) == 40, "distinct entries")


def check_b(out, seed, n):
    final = f"S{n - 1}"
    blocks = defaultdict(list)
    for c in read(out / f"B-votes-{seed}.csv"):
        blocks[c["theme"], c["against"], int(c["block"])].append(c)
    require(len(blocks) == 12, "B groups")
    for theme in HELDOUT:
        versions = []
        for ref in ("S0", "S1"):
            used = {}
            for j in range(2):
                rows = blocks[theme, ref, j]
                validate_votes(rows)
                expected = {(s, aid): 2 for s in (ref, final) for aid in POET_IDS}
                require(Counter((r["stage"], r["agent_id"]) for r in rows) == expected, "B balance")
                for c in rows:
                    require(c["id"] not in used, "B repetition within comparison")
                    used[c["id"]] = c
            versions.append({k: r["haiku"] for k, r in used.items() if r["stage"] == final})
        require(versions[0] == versions[1], "B different final decks")
    return len(blocks)


def verify(root):
    result = Counter()
    with closing(sqlite3.connect((root / "state.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        for phase, (n, start, count) in PLAN.items():
            out = root / phase
            cfg = json.loads((out / "config.json").read_text(encoding="utf8"))
            for seed in range(start, start + count):
                audit(out, cfg, seed, db)
                result[phase + "_trials"] += 1
                if phase != "screen":
                    result["B_groups"] += check_b(out, seed, n)
                seen_ids = set()
                for tag, raw in db.execute(
                    "SELECT tag,data FROM rounds WHERE tag LIKE ?", (f"{seed}/%",)
                ):
                    _, arm, r = tag.split("/")
                    item = json.loads(raw)
                    record = item["record"]
                    require(record["theme"] not in HELDOUT, "held-out theme in training")
                    candidates = record["candidates"]
                    validate_votes(candidates)
                    winners = {c["agent_id"] for c in candidates if c["selected"]}
                    expected = set(POET_IDS)
                    if arm == "P4":
                        expected -= winners
                    if arm == "fixed" or int(r) == n:
                        expected = set()
                    require(set(item["requested"]) == expected, tag)
                    for p in record["agent_strategies"]:
                        a = p["agent_id"]
                        if a not in expected:
                            require(p["strategy_text"] == item["after"][a], tag)
                    seen_ids.update(c["id"] for c in candidates + item["hidden"])
                    result["arm_rounds"] += 1
                result["generated_A"] += len(seen_ids)
        result["stored_calls"] = db.execute("SELECT COUNT(*) FROM calls").fetchone()[0]
        result["failures"] = db.execute("SELECT COUNT(*) FROM failures").fetchone()[0]
    print(dict(result))


def stress():
    # Synthetic repeated $0.05 settlements. Never access the live ledger or the provider.
    with closing(sqlite3.connect(":memory:")) as db:
        db.execute("CREATE TABLE ledger(id PRIMARY KEY, operation, amount, state)")
        db.execute("INSERT INTO ledger VALUES('prior','prior',?,'settled')", (money.PRIOR,))
        db.commit()
        sends = 0
        try:
            for i in range(10000):
                money.reserve(db, str(i), "mock", money.bound(5000))
                sends += 1
                money.settle(db, str(i), 50_000)
        except money.BudgetStop as exc:
            status = money.balance(db)
            require(
                0 <= status["available"] < money.bound(5000) and status["pending"] == 0,
                "budget guard",
            )
            print("Simulated stop", sends, status, str(exc))
            return
        raise AssertionError("Budget exceeded")


def main():
    verify(Path(sys.argv[1]).resolve())
    stress()
