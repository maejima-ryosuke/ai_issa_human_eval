"""Offline analysis of astra_diverse3. Requires tiktoken. No API calls."""

import json
import sqlite3
from contextlib import closing
from itertools import combinations
from pathlib import Path
from statistics import mean

import tiktoken

from issa.adapters.files import write_csv
from issa.application.strategy_generation import build_strategy_update_prompt_for_agent
from issa.domain.reproducibility import normalized
from issa.domain.strategy_config import POET_IDS, build_exp01_strategy_config


def main():
    out = Path(__file__).resolve().parents[1] / "long_runs" / "astra_diverse3"
    with closing(sqlite3.connect((out / "state.sqlite").as_uri() + "?mode=ro", uri=True)) as db:
        records = [
            json.loads(
                db.execute("SELECT data FROM rounds WHERE tag=?", (f"42/every/{n}",)).fetchone()[0]
            )["record"]
            for n in (1, 2, 3)
        ]
        calls = [json.loads(row[0]) for row in db.execute("SELECT info FROM calls")]
    fees = json.loads((out / "budget100.json").read_text(encoding="utf8"))["per_job"]
    enc = tiktoken.get_encoding("o200k_base")

    def tokens(s):
        return len(enc.encode_ordinary(s))

    def grams(s):
        s = normalized(s)
        return {s[i : i + 3] for i in range(len(s) - 2)}

    def policies(record):
        return [a["strategy_text"] for a in record["agent_strategies"]]

    def parts(history, aid, depth, peers):
        cfg = build_exp01_strategy_config()
        cfg.own_history_rounds = depth
        cfg.peer_visibility.strategy_table = peers
        prompt = build_strategy_update_prompt_for_agent(history, aid, 5, cfg)
        pre, rest = prompt.split("# 今回の選の結果")
        common, private = rest.split("# あなたのこれまでの記録")
        table, _, peer = common.partition("# 各参加者の作句方針と成績")
        own, end = private.split("# 出力")
        return [
            tokens(prompt) - sum(map(tokens, [table, peer, own])),
            tokens(table),
            tokens(peer),
            tokens(own),
        ]

    def components(history, depth=10, peers=True):
        return list(map(mean, zip(*(parts(history, aid, depth, peers) for aid in POET_IDS))))

    observed = []
    for n, record in enumerate(records, 1):
        ps = policies(record)
        sizes = list(map(len, ps))
        sim = mean(len(a & b) / len(a | b) for a, b in combinations(map(grams, ps), 2))
        print(
            n,
            mean(sizes),
            min(sizes),
            max(sizes),
            round(sim, 4),
            [
                sum(k in p for p in ps)
                for k in ["生活", "五七五", "音読", "四句", "人と人", "取り合わ", "過ぎた時間"]
            ],
        )
        if n <= 2:
            actual = [
                i["usage"]["input_tokens"]
                for i in calls
                if i["operation"].startswith("strategy/") and int(i["operation"].split("/")[3]) == n
            ]
            assert len(actual) == 10
            parts_raw = components(records[:n])
            factor = mean(actual) / sum(parts_raw)
            adj = [round(x * factor, 1) for x in parts_raw]
            print("raw", parts_raw, "adjusted", adj, "actual", mean(actual))
            observed.append(
                dict(
                    update=n,
                    actual=mean(actual),
                    instructions=adj[0],
                    votes=adj[1],
                    policy_table=adj[2],
                    own=adj[3],
                )
            )
    write_csv(out / "prompt_parts.csv", observed)
    print("common tokens raw at R2", sum(parts_raw[:3]))

    # Hold round 3 policies/poems steady thereafter. Keep the measured output length.
    def project(depth, peers, cache=False):
        pricing = []
        for n in range(1, depth + 3):
            hist = [dict(records[min(i, 2)], round=i + 1) for i in range(n)]
            intro, votes, table, own = components(hist, depth, peers)
            common = (intro + votes + table) * factor
            # Explicit shared prefix, one write + nine reads. Optimistic approximation.
            unit = (10 + 9 * 0.4) / 10 if cache and common >= 1024 else 8
            inp = (common * unit + own * factor * 8) / 1e6
            output = fees["update1" if n == 1 else "update2"][3] * 40 / 1e6
            pricing.append(10 * (inp + output))
        for N in (10, 20, 25, 30, 35, 40, 50, 60, 80, 100):
            others = (
                fees["initial"][0]
                + 10 * N * fees["base"][0]
                + 10 * (N - 1) * fees["adapted"][0]
                + (2 * N - 1) * fees["feedback"][0]
                + N * fees["blind"][0]
            )
            cost = others + sum(pricing[min(n, len(pricing) - 1)] for n in range(N - 1))
            yield dict(rounds=N, history=depth, peer_table=peers, cache=cache, usd=round(cost, 3))

    scenarios = []
    for params in [
        (10, True),
        (3, True),
        (1, True),
        (10, False),
        (3, False),
        (1, False),
        (10, True, True),
        (3, True, True),
        (1, True, True),
    ]:
        rows = list(project(*params))
        print(params, [r["usd"] for r in rows])
        scenarios.extend(rows)
    write_csv(out / "budget_options.csv", scenarios)


if __name__ == "__main__":
    main()
