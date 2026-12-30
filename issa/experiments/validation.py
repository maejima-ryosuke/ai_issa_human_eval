"""Audit a finished paired pilot and summarize between-arm differences."""

import argparse
import csv
import json
import random
import sqlite3
import statistics
from contextlib import closing
from pathlib import Path

from issa.adapters.files import write_csv
from issa.domain.metrics import duplicate_rows, trend
from issa.domain.reproducibility import normalized


def require(ok, message):
    if not ok:
        raise ValueError(message)


def audit(out, cfg, seed, db):
    with (out / f"trace-{seed}.csv").open(encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))
    total = cfg["rounds"] * len(cfg["arms"]) * 10
    initial = json.loads((out / f"initial-{seed}.json").read_text(encoding="utf8"))
    require(len(set(map(normalized, initial.values()))) == 10, "initial strategies")
    data, positions, grades = {}, {}, {}
    shown = {
        normalized(c["haiku"])
        for (raw,) in db.execute("SELECT data FROM rounds WHERE tag LIKE ?", (f"{seed}/%",))
        for c in json.loads(raw)["record"]["candidates"]
    }
    trace = {(r["arm"], int(r["round"]), r["agent_id"]): r for r in rows}
    require(len(trace) == total, "duplicate IDs")
    themes, effects = {}, {}
    for arm in cfg["arms"]:
        rates = []
        previous = initial
        for n in range(1, cfg["rounds"] + 1):
            tag = f"{seed}/{arm}/{n}"
            item = db.execute("SELECT data FROM rounds WHERE tag=?", (tag,)).fetchone()
            require(item, f"incomplete: {tag}")
            item = json.loads(item[0])
            data[arm, n] = item
            rec = item["record"]
            require(len(rec["candidates"]) == 40 and len(item["hidden"]) == 10, tag)
            if n == 1:
                first = data[cfg["arms"][0], 1]
                require(rec == first["record"], "shared round")
            require(rec["theme"] == themes.setdefault(n, rec["theme"]), tag)
            before = {p["agent_id"]: p["strategy_text"] for p in rec["agent_strategies"]}
            require(previous is None or before == previous, f"policy chain: {tag}")
            if arm == "fixed" or (arm == "once" and n > 1):
                require(before == item["after"], f"unexpected update: {tag}")
            previous = item["after"]
            scores = []
            for c in item["hidden"]:
                r = trace[arm, n, c["agent_id"]]
                key = normalized(c["haiku"])
                c["exposed"] = key in shown
                require(r["haiku"] == c["haiku"] and r["exposed"] == str(c["exposed"]), tag)
                if c["exposed"]:
                    require(not r["score"] and not r["position"], "exposed poem scored")
                    continue
                require(c["haiku"] == r["haiku"] and int(r["score"]) in (1, 2, 3), tag)
                pos = int(r["position"])
                require(positions.setdefault(pos, (n, key)) == (n, key), tag)
                require(grades.setdefault((n, key), (pos, r["score"])) == (pos, r["score"]), tag)
                scores.append(int(r["score"]))
            rates.append(scores.count(3) / len(scores) if scores else None)
        effects[arm] = trend(rates)
    require(sorted(positions) == list(range(1, len(positions) + 1)), "blind positions")
    with (out / f"duplicates-{seed}.csv").open(encoding="utf-8-sig") as f:
        require(
            list(csv.DictReader(f))
            == [
                {k: str(v) for k, v in row.items()}
                for row in duplicate_rows(data, cfg["arms"], cfg["rounds"])
            ],
            "duplicate counts",
        )
    return effects


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    out = parser.parse_args().out.resolve()
    cfg = json.loads((out / "config.json").read_text(encoding="utf8"))
    print("LIVE" if cfg["live"] else "MOCK - engineering check only")
    with closing(sqlite3.connect((out / "state.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        trials = [audit(out, cfg, s, db) for s in range(cfg["seed"], cfg["seed"] + cfg["trials"])]
    print("Audit passed:", len(trials), "trials,", cfg["rounds"], "rounds per arm")
    if "fixed" not in cfg["arms"] or len(cfg["arms"]) < 2:
        return
    result = []
    for arm in cfg["arms"]:
        if arm == "fixed":
            continue
        diffs = [t[arm] - t["fixed"] for t in trials if None not in (t[arm], t["fixed"])]
        row = dict(
            arm=arm,
            pairs=len(diffs),
            undefined=len(trials) - len(diffs),
            mean_delta_rho=statistics.mean(diffs) if diffs else None,
            sd=statistics.stdev(diffs) if len(diffs) > 1 else None,
            exploratory_low=None,
            exploratory_high=None,
        )
        if len(diffs) >= 10:
            rng = random.Random(cfg["seed"])
            means = sorted(statistics.mean(rng.choices(diffs, k=len(diffs))) for _ in range(4000))
            row.update(exploratory_low=means[100], exploratory_high=means[3899])
        result.append(row)
    write_csv(out / "paired.csv", result)
