import hashlib
import json
import time

from issa.domain.reproducibility import dump, rng
from issa.domain.strategy_config import POET_IDS


class ExperimentClient:
    """Persist each successful response, including retries inside generate_haiku."""

    def __init__(self, db, args):
        self.db = db
        from issa.adapters import experiment_budget as budget

        self.live = args.live
        if args.live and (
            args.provider != "OpenAI" or args.model != budget.MODEL or args.max_calls < 1
        ):
            raise budget.BudgetStop("Only capped GPT-6.3 Astra requests are supported")
        self.limit = args.max_calls
        self.count = 0
        self.last = {}
        db.execute("CREATE TABLE IF NOT EXISTS calls(id TEXT PRIMARY KEY, answer, info, seconds)")
        db.execute("CREATE TABLE IF NOT EXISTS failures(operation, error, seconds)")

    def get_last_call_info(self):
        return self.last

    def generate_text(self, user_input, *, operation="generate_text", **kwargs):
        key = hashlib.sha256(dump([operation, user_input, kwargs]).encode()).hexdigest()
        row = self.db.execute("SELECT answer, info FROM calls WHERE id=?", (key,)).fetchone()
        if row:
            self.last = json.loads(row[1])
            return row[0]
        start = time.monotonic()
        if self.live:
            if self.count >= self.limit:
                raise SystemExit("Call limit reached. Repeat the command to resume.")
            self.count += 1
            try:
                from issa.adapters import experiment_budget as budget

                answer, self.last = budget.live_request(
                    budget.LEDGER, key, operation, user_input, kwargs
                )
            except Exception as exc:
                self.db.execute(
                    "INSERT INTO failures VALUES(?,?,?)",
                    (operation, type(exc).__name__, time.monotonic() - start),
                )
                self.db.commit()
                raise
        else:
            r = rng(key)
            if operation.startswith("initial/"):
                answer = dump(
                    {"strategies": [f"模擬初期方針{i}-{r.getrandbits(32):08x}" for i in POET_IDS]}
                )
            elif operation.startswith("generate_haiku"):
                count = 4 if operation.startswith("generate_haiku_B/") else 5
                answer = "\n".join(f"模擬句{r.getrandbits(64):016x}" for _ in range(count))
            elif operation.startswith("select/"):
                answer = dump(r.sample(range(1, 41), 5))
            elif operation.startswith("judge"):
                answer = dump([r.randint(1, 3) for _ in user_input.splitlines()])
            else:
                answer = f"模擬方針{r.getrandbits(64):016x}"
        self.last["operation"] = operation
        self.db.execute(
            "INSERT INTO calls VALUES(?,?,?,?)",
            (key, answer, dump(self.last), time.monotonic() - start),
        )
        if self.live:
            self.db.commit()
        return answer
