"""Extrapolate a completed three-round, shared-start fixed/every pilot."""

import json
import sqlite3
import statistics
import sys
from collections import defaultdict
from contextlib import closing
from pathlib import Path

from issa.adapters.llm_clients import OPENAI_PRICING_PER_MTOK
from issa.application.strategy_generation import build_strategy_update_prompt_for_agent
from issa.domain.strategy_config import POET_IDS, build_exp01_strategy_config


def estimate(out):
    out = out.resolve()
    cfg = json.loads((out / "config.json").read_text(encoding="utf8"))
    if not (
        cfg["live"]
        and cfg["arms"] == ["fixed", "every"]
        and cfg["trials"] == 1
        and cfg["rounds"] == 3
        and (out / "summary.csv").exists()
    ):
        raise ValueError("Expected a completed live fixed/every three-round pilot")
    rate = OPENAI_PRICING_PER_MTOK[cfg["model"]]
    groups = defaultdict(list)
    with closing(sqlite3.connect((out / "state.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        records = [
            json.loads(
                db.execute(
                    "SELECT data FROM rounds WHERE tag=?", (f"{cfg['seed']}/every/{n}",)
                ).fetchone()[0]
            )["record"]
            for n in (1, 2, 3)
        ]
        for info, sec in db.execute("SELECT info,seconds FROM calls"):
            item = json.loads(info)
            op, _, arm, *rest = item["operation"].split("/")
            if op == "generate_haiku":
                key = "adapted" if arm in ("updated", "every") else "base"
            elif op == "strategy":
                key = "update" + rest[0]
            elif op == "judge":
                key = "blind" if arm == "blind" else "feedback"
            elif op == "initial":
                key = "initial"
            else:
                raise ValueError(op)
            groups[key].append(
                (
                    item["estimated_cost_usd"],
                    sec,
                    item["usage"]["input_tokens"],
                    item["usage"]["output_tokens"],
                )
            )
    expected = dict(initial=1, base=30, adapted=20, feedback=5, update1=10, update2=10, blind=3)
    means = {}
    for key, size in expected.items():
        rows = groups[key]
        if not rows:
            raise ValueError(f"Incomplete {key}")
        means[key] = [sum(col) / size for col in zip(*rows)]
        print(
            key,
            len(rows),
            "USD, seconds, input, output per job incl retries",
            [round(v, 5) for v in means[key]],
        )

    # Approximate mature history by repeating the last observed policies and poems.
    # Calibrate the input token/character ratio on the second real update.
    config = build_exp01_strategy_config()
    config.own_history_rounds = cfg["history"]
    config.rounds = 100

    def chars(n):
        history = [dict(records[min(i, 2)], round=i + 1) for i in range(n)]
        return statistics.mean(
            len(build_strategy_update_prompt_for_agent(history, a, selected_count=5, config=config))
            for a in POET_IDS
        )

    reference = chars(2)
    lengths = {k: chars(k) for k in range(3, cfg["history"] + 3)}
    extra_tokens = sum(
        10 * means["update2"][2] * (lengths[min(n, max(lengths))] / reference - 1)
        for n in range(3, 100)
    )
    extra_usd = extra_tokens * rate["input"] / 1e6
    scenarios = {
        "fixed": dict(initial=1, base=1000, feedback=100, blind=50),
        "every": dict(
            initial=1, base=10, adapted=990, feedback=100, update1=10, update2=980, blind=50
        ),
        "paired": dict(
            initial=1, base=1000, adapted=990, feedback=199, update1=10, update2=980, blind=100
        ),
    }
    result = {}
    for arm, counts in scenarios.items():
        usd, seconds, inp, generated = [
            sum(means[k][i] * v for k, v in counts.items()) for i in range(4)
        ]
        delta = extra_usd if arm != "fixed" else 0
        result[arm] = dict(
            calls=sum(counts.values()),
            short_history_usd=round(usd, 3),
            history_extra_usd=round(delta, 3),
            estimated_usd=round(usd + delta, 3),
            serial_hours=round(seconds / 3600, 3),
        )
        print(arm, result[arm])
    print("Per additional 1000 input tokens per update:", 990 * rate["input"] / 1000, "USD")
    print("Per additional 100 output tokens per update:", 990 * rate["output"] / 10000, "USD")
    (out / "budget100.json").write_text(
        json.dumps(dict(per_job=means, scenarios=result), indent=2), encoding="utf8"
    )


if __name__ == "__main__":
    estimate(Path(sys.argv[1]))
