import statistics
from itertools import combinations

from issa.domain.reproducibility import normalized


def duplicate_rows(data, arms, rounds):
    rows = []
    for arm in arms:
        previous = set()
        for n in range(1, rounds + 1):
            item = data[arm, n]
            agents = {}
            within = prior = 0
            for c in item["record"]["candidates"] + item["hidden"]:
                key = normalized(c["haiku"])
                ids = agents.setdefault(key, set())
                within += c["agent_id"] in ids
                ids.add(c["agent_id"])
                prior += key in previous
            previous.update(agents)
            rows.append(
                dict(
                    arm=arm,
                    round=n,
                    theme=item["record"]["theme"],
                    generated=50,
                    distinct=len(agents),
                    extra=50 - len(agents),
                    within_agent=within,
                    across_agents=sum(len(a) - 1 for a in agents.values()),
                    prior_round=prior,
                    exposed=sum(c["exposed"] for c in item["hidden"]),
                )
            )
    return rows


def trend(rates):
    rates = [v for v in rates if v is not None]
    if len(set(rates)) < 2:
        return None
    ordered = sorted(rates)
    ranks = {v: ordered.index(v) + (ordered.count(v) - 1) / 2 for v in set(rates)}
    return statistics.correlation(range(len(rates)), [ranks[v] for v in rates])


def similarity(texts):
    grams = [{s[i : i + 3] for i in range(len(s) - 2)} for s in map(normalized, texts)]
    return statistics.mean(len(a & b) / max(1, len(a | b)) for a, b in combinations(grams, 2))
