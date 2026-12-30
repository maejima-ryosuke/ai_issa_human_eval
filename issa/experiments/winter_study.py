"""Winter experiment. Offline by default. One directory for all study stages."""

import argparse
import json
import sqlite3
from contextlib import closing
from pathlib import Path
from types import SimpleNamespace

from issa.adapters import experiment_budget as money
from issa.adapters.experiment_client import ExperimentClient
from issa.adapters.files import ROOT, freeze, read, source_fingerprint, write_csv
from issa.application import study_protocol as protocol
from issa.domain.reproducibility import dump
from issa.domain.study import ARMS, HELDOUT, PLAN, average, choose, sign_test
from issa.experiments import trials as run
from issa.experiments.reports import supplement
from issa.experiments.validation import audit


def phase(root, name, winner, client, db, first_only=False):
    n, start, count = PLAN[name]
    out = root / name
    out.mkdir(exist_ok=True)
    arms = ["fixed", *(ARMS if name == "screen" else [winner])]
    args = SimpleNamespace(rounds=n, arms=arms, out=out, heldout=HELDOUT, study=True, history=1)
    cfg = dict(rounds=n, arms=arms, seed=start, trials=count, live=bool(client.live))
    freeze(out / "config.json", cfg)
    results, b_rows, pairs, blocks = [], [], [], []
    for seed in range(start, start + (1 if first_only else count)):
        print(name, seed, flush=True)
        summary = run.trial(args, db, client, seed)
        effects = audit(out, cfg, seed, db)
        rates = read(out / f"rates-{seed}.csv")
        costs = dict.fromkeys(arms, 0)
        for (raw,) in db.execute(
            "SELECT info FROM calls WHERE json_extract(info,'$.operation') LIKE ?", (f"%/{seed}/%",)
        ):
            info = json.loads(raw)
            fields = info["operation"].split("/")
            if fields[1] == str(seed) and fields[2] in costs:
                costs[fields[2]] += info.get("estimated_cost_usd") or 0
        for arm in arms:
            seq = [
                float(r["high_rate"]) if r["high_rate"] else None for r in rates if r["arm"] == arm
            ]
            for i in range(0, n, 10):
                blocks.append(
                    dict(
                        seed=seed,
                        arm=arm,
                        start=i + 1,
                        end=min(i + 10, n),
                        mean=average(seq[i : i + 10]),
                    )
                )
            for row in summary:
                if row["arm"] == arm and row["through"] == n:
                    row.update(
                        first_half=average(seq[: n // 2]),
                        second_half=average(seq[n // 2 :]),
                        usd=costs[arm],
                    )
        for row in summary:
            for field in ("first_half", "second_half", "usd"):
                row.setdefault(field, None)
        results.extend(summary)
        write_csv(out / "summary.csv", results)
        write_csv(out / "blocks.csv", blocks)
        if name != "screen":
            f, d = effects["fixed"], effects[winner]
            pairs.append(
                dict(seed=seed, fixed=f, updated=d, delta=d - f if None not in (f, d) else None)
            )
            write_csv(out / "A-pairs.csv", pairs)
            b_rows.extend(supplement(client, db, out, seed, winner, n))
            write_csv(out / "B-by-theme.csv", b_rows)
    if first_only:
        return
    if name == "screen":
        ranking = choose(results)
        chosen = ranking[0]["arm"] if ranking and ranking[0]["eligible"] else None
        if not client.live and not chosen:
            chosen = "P0"  # exercise downstream code even with random mock outcomes
        freeze(root / "selection.json", dict(mock=not client.live, ranking=ranking, chosen=chosen))
        return chosen
    report = dict(mock=not client.live, arm=winner, independent_trials=count)
    if name == "confirm":
        report["A_sign"] = sign_test([r["updated"] for r in pairs])
        report["A_mean_delta"] = average([r["delta"] for r in pairs])
    for ref in ("S0", "S1"):
        group = [r for r in b_rows if r["against"] == ref]
        report["B_vs_" + ref] = dict(
            selected=sum(x["selected"] for x in group),
            slots=sum(x["slots"] for x in group),
            special=sum(x["special"] for x in group),
        )
    freeze(out / "result.json", report)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--out", type=Path, default=ROOT / "long_runs" / "winter_mock_v3")
    p.add_argument("--stage", choices=["pilot", "screen", "long", "confirm", "all"], default="all")
    p.add_argument("--live", action="store_true")
    p.add_argument("--max-calls", type=int, default=0)
    a = p.parse_args(argv)
    if a.live:
        if a.stage == "all" or a.max_calls <= 0 or a.out.name.startswith("winter_mock"):
            p.error("Live requires a separate --out, one stage and a positive --max-calls")
        with closing(money.connect(money.LEDGER)) as ledger:
            print("micro-USD", money.balance(ledger))
    root = a.out.resolve()
    root.mkdir(parents=True, exist_ok=True)
    fingerprint = source_fingerprint()
    freeze(
        root / "plan.json",
        dict(
            live=a.live,
            model=money.MODEL,
            plan=json.loads(dump(PLAN)),
            fingerprint=fingerprint,
            heldout=list(HELDOUT),
            rubric=run.RUBRIC,
            selection=protocol.SELECT,
        ),
    )
    a.provider, a.model = "OpenAI", money.MODEL
    with closing(sqlite3.connect(root / "state.sqlite")) as db:
        db.execute("CREATE TABLE IF NOT EXISTS rounds(tag TEXT PRIMARY KEY,data)")
        client = ExperimentClient(db, a)
        try:
            if a.stage in ("all", "pilot", "screen"):
                winner = phase(root, "screen", None, client, db, a.stage == "pilot")
            else:
                winner = json.loads((root / "selection.json").read_text(encoding="utf8"))["chosen"]
            if a.stage in ("pilot", "screen"):
                return
            if winner not in ARMS:
                raise SystemExit("No eligible condition. Stop before confirmation.")
            for stage in ("long", "confirm"):
                if a.stage in (stage, "all"):
                    phase(root, stage, winner, client, db)
        finally:
            run.report(db, root)
            if a.live:
                with closing(money.connect(money.LEDGER)) as ledger:
                    print("micro-USD", money.balance(ledger))
