import json
import statistics

from issa.adapters.files import write_csv
from issa.application.haiku_generation import generate_haiku
from issa.application.study_protocol import select
from issa.domain.metrics import similarity
from issa.domain.reproducibility import dump, rng
from issa.domain.study import HELDOUT


def diagnostics(args, seed, data):
    rows = []
    for (arm, n), item in data.items():
        before = {p["agent_id"]: p["strategy_text"] for p in item["record"]["agent_strategies"]}
        visible = item["record"]["candidates"]
        rows.append(
            dict(
                arm=arm,
                round=n,
                requested=len(item["requested"]),
                changed=sum(before[a] != item["after"][a] for a in before),
                winners=len({c["agent_id"] for c in visible if c["selected"]}),
                avg_length=statistics.mean(map(len, before.values())),
                policy_jaccard=similarity(before.values()),
                poem_jaccard=similarity([c["haiku"] for c in visible + item["hidden"]]),
            )
        )
    write_csv(args.out / f"diagnostics-{seed}.csv", rows)


def supplement(client, db, out, seed, arm, n):
    def read(r):
        return json.loads(
            db.execute("SELECT data FROM rounds WHERE tag=?", (f"{seed}/{arm}/{r}",)).fetchone()[0]
        )

    initial = {p["agent_id"]: p["strategy_text"] for p in read(1)["record"]["agent_strategies"]}
    final = f"S{n - 1}"
    snapshots = {"S0": initial, "S1": read(1)["after"], final: read(n - 1)["after"]}
    if snapshots[final] != read(n)["after"]:
        raise ValueError("Unexpected update after last round")
    (out / f"snapshots-{seed}.json").write_text(dump(snapshots), encoding="utf8")
    rows, summary = [], []
    for theme in HELDOUT:
        decks = {}
        for stage, policies in snapshots.items():
            decks[stage] = []
            for aid, policy in policies.items():
                tag = f"{seed}/{arm}/{theme}/{stage}/{aid}"
                poems = generate_haiku(
                    client,
                    strategy=policy,
                    count=4,
                    theme=theme,
                    operation=f"generate_haiku_B/{tag}",
                    allow_duplicates=True,
                )
                entries = [
                    dict(id=f"{tag}/{i}", stage=stage, agent_id=aid, haiku=p)
                    for i, p in enumerate(poems)
                ]
                rng(tag).shuffle(entries)
                decks[stage].extend(entries)
        for ref in ("S0", "S1"):
            selected = special = 0
            for block in range(2):
                tag = f"B/{seed}/{arm}/{theme}/{ref}/{block}"
                pool = [
                    dict(c)
                    for stage in (ref, final)
                    for i, c in enumerate(decks[stage])
                    if (i % 4) // 2 == block
                ]
                rng(tag).shuffle(pool)
                select(client, theme, pool, tag)
                rows.extend(dict(theme=theme, against=ref, block=block, **c) for c in pool)
                selected += sum(c["selected"] and c["stage"] == final for c in pool)
                special += sum(c["rank"] == "特選" and c["stage"] == final for c in pool)
                db.commit()
            summary.append(
                dict(
                    seed=seed,
                    theme=theme,
                    against=ref,
                    final=final,
                    selected=selected,
                    slots=10,
                    special=special,
                )
            )
    write_csv(out / f"B-votes-{seed}.csv", rows)
    write_csv(out / f"B-result-{seed}.csv", summary)
    return summary
