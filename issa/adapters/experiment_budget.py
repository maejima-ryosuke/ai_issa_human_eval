"""Project-wide, fail-closed reservation ledger. All amounts are integer micro-USD."""

import argparse
import json
import os
import sqlite3
from contextlib import closing
from decimal import ROUND_CEILING, Decimal
from pathlib import Path

MODEL = "gpt-6.3-astra"
CAP = 460_000_000
PRIOR = 5_000_000
CONTEXT = 1_050_000
# Standard tier, no tools. Also cover long context and default 30-minute cache writes.
MAX_INPUT_RATE = 20
MAX_OUTPUT_RATE = 60
LEDGER = Path(os.environ.get("LOCALAPPDATA") or Path.home()) / "AI-Issa" / "winter460.sqlite"


class BudgetStop(RuntimeError):
    pass


def micros(value):
    d = Decimal(value)
    if not d.is_finite() or d < 0 or d > 460:
        raise ValueError("Expected USD between 0 and 460")
    return int((d * 1_000_000).to_integral_value(rounding=ROUND_CEILING))


def init(path, prior):
    if not PRIOR <= prior <= CAP:
        raise BudgetStop("Set aside at least $5 for prior use.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb"):
        pass
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(
            "CREATE TABLE ledger (id TEXT PRIMARY KEY, operation TEXT, amount INTEGER NOT NULL, state TEXT)"
        )
        db.execute("INSERT INTO ledger VALUES('prior','prior',?,'settled')", (prior,))


def connect(path):
    if not path.is_file():
        raise BudgetStop("Missing budget ledger. Never reinitialize a lost ledger.")
    return sqlite3.connect(path.resolve().as_uri() + "?mode=rw", uri=True, timeout=10)


def balance(db):
    prior = db.execute("SELECT amount FROM ledger WHERE id='prior'").fetchone()
    if not prior or prior[0] < PRIOR:
        raise BudgetStop("Invalid opening balance")
    used, pending = db.execute("SELECT sum(amount),sum(state='pending') FROM ledger").fetchone()
    return dict(ceiling=CAP, committed=used, available=CAP - used, pending=pending)


def reserve(db, key, op, maximum):
    if type(maximum) is not int or maximum <= 0:
        raise BudgetStop("Invalid reservation")
    with db:
        db.execute("BEGIN IMMEDIATE")
        status = balance(db)
        if status["pending"]:
            raise BudgetStop("Pending request: verify provider usage before any further calls.")
        if maximum > status["available"]:
            raise BudgetStop(
                f"Stopped before sending {op}: need {maximum}, available {status['available']} micro-USD"
            )
        if db.execute("SELECT 1 FROM ledger WHERE id=?", (key,)).fetchone():
            raise BudgetStop(
                "Request already charged but response missing. Restore the original run."
            )
        db.execute("INSERT INTO ledger VALUES(?,?,?,'pending')", (key, op, maximum))


def settle(db, key, cost):
    with db:
        if (
            type(cost) is not int
            or cost <= 0
            or db.execute(
                "UPDATE ledger SET amount=?,state='settled' WHERE id=? AND state='pending' AND amount>=?",
                (cost, key, cost),
            ).rowcount
            != 1
        ):
            raise BudgetStop("Invalid charge. Reservation retained.")


def bound(output):
    if type(output) is not int or not 1 <= output <= 5000:
        raise BudgetStop("Invalid output cap")
    return CONTEXT * MAX_INPUT_RATE + output * MAX_OUTPUT_RATE


def conservative_cost(usage, output):
    i, o = usage.input_tokens, usage.output_tokens
    if (
        type(i) is not int
        or type(o) is not int
        or not 0 < i <= CONTEXT
        or not 0 <= o <= output
        or usage.total_tokens != i + o
    ):
        raise BudgetStop("Missing or inconsistent usage. Reservation retained.")
    return i * 10 + o * 40 if i <= 272000 else i * 20 + o * 60


def live_request(path, key, op, prompt, options):
    from openai import OpenAI

    limit = options["max_output_tokens"]
    with closing(connect(path)) as db:
        with OpenAI(max_retries=0, base_url="https://api.openai.com/v1") as api:
            reserve(db, key, op, bound(limit))
            # Exceptions, unknown billing or process death leave the reservation in place.
            response = api.responses.create(
                model=MODEL,
                input=prompt,
                instructions=options.get("instructions") or "",
                reasoning={"effort": "low"},
                max_output_tokens=limit,
                store=False,
                service_tier="default",
            )
            if getattr(response, "service_tier", None) not in (None, "default"):
                raise BudgetStop("Unexpected service tier")
            usage = response.usage
            cost = conservative_cost(usage, limit)
            details = getattr(usage, "input_tokens_details", None)
            info = dict(
                operation=op,
                request_id=response.id,
                model=response.model,
                usage=dict(
                    input_tokens=usage.input_tokens,
                    output_tokens=usage.output_tokens,
                    cached_tokens=getattr(details, "cached_tokens", None),
                ),
                estimated_cost_usd=cost / 1e6,
            )
            settle(db, key, cost)
            return response.output_text.strip(), info


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--init-prior-usd", type=micros)
    args = p.parse_args()
    if args.init_prior_usd is not None:
        init(LEDGER, args.init_prior_usd)
    with closing(connect(LEDGER)) as db:
        print(LEDGER, json.dumps(balance(db)))
