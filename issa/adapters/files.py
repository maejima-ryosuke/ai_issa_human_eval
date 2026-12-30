import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def source_fingerprint():
    """Bind resumable runs to the experiment code and templates."""
    digest = hashlib.sha256()
    paths = list((ROOT / "prompts").rglob("*.j2"))
    for layer in ("domain", "application", "adapters", "experiments"):
        paths.extend((ROOT / "issa" / layer).glob("*.py"))
    for path in sorted(paths):
        if path.name == "selection_worker.py":
            continue
        digest.update(path.relative_to(ROOT).as_posix().encode() + b"\0")
        digest.update(hashlib.sha256(path.read_bytes()).digest())
    return digest.hexdigest()


def write_csv(path, rows):
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def read(path):
    with path.open(encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def freeze(path, value):
    if path.exists():
        if json.loads(path.read_text(encoding="utf8")) != value:
            raise ValueError(f"Plan changed: {path}")
    else:
        with path.open("x", encoding="utf8") as f:
            json.dump(value, f, ensure_ascii=False, indent=2)
