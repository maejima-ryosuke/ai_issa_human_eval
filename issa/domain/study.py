import math
import statistics as stats

ARMS = ("P0", "P2", "P3", "P4")
HELDOUT = ("春の川", "夕涼み", "雪兎")
RANKS = ("特選", "並選", "落選")
PLAN = {"screen": (12, 101, 3), "long": (100, 201, 1), "confirm": (20, 301, 12)}


def choose(summary):
    def values(arm):
        return {r["seed"]: r for r in summary if r["arm"] == arm and int(r["through"]) == 12}

    fixed = values("fixed")
    ranking = []
    for arm in ARMS:
        d = values(arm)
        valid = [
            s for s in d if d[s]["rho"] not in ("", None) and fixed[s]["rho"] not in ("", None)
        ]
        if len(valid) != 3:
            continue
        rho = stats.median(float(d[s]["rho"]) for s in valid)
        diff = stats.median(float(d[s]["rho"]) - float(fixed[s]["rho"]) for s in valid)
        if any(d[s]["second_half"] in ("", None) for s in valid):
            continue
        late = stats.mean(float(d[s]["second_half"]) for s in valid)
        cost = sum(float(d[s]["usd"]) for s in valid)
        ranking.append(
            dict(arm=arm, rho=rho, delta=diff, late=late, usd=cost, eligible=rho > 0 and diff > 0)
        )
    ranking.sort(key=lambda r: (r["eligible"], r["delta"], r["late"], -r["usd"]), reverse=True)
    return ranking


def sign_test(values):
    v = [r for r in values if r is not None and r != 0]
    pos = sum(x > 0 for x in v)
    n = len(v)
    p = min(1, 2 * sum(math.comb(n, i) for i in range(min(pos, n - pos) + 1)) / 2**n) if n else None
    return dict(
        valid=n,
        positive=pos,
        negative=n - pos,
        ties=values.count(0),
        undefined=values.count(None),
        two_sided_p=p,
    )


def average(seq):
    valid = [x for x in seq if x is not None]
    return stats.mean(valid) if valid else None
