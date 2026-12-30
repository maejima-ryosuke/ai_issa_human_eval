"""
GitHub Actions から非同期起動されるワーカー（haiku_loop 統合版）。
- 既存の issa.adapters.llm_clients / issa.application.haiku_generation / issa.application.strategy_generation を直接利用。
- 仕様書 3.1〜3.3（10体×4句=40句、B固定 vs D毎回見直し、最終評価はB40+D40を各俳人2句ずつ2組へ分割）を実装。
- dry_run=True の実験ではLLM APIを呼ばずに模擬句・模擬方針で全工程を検証可能。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

# リポジトリルートを sys.path に追加
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from issa.adapters.selection_worker import run_job  # noqa: E402

if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--job-type", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    run_job(args.experiment_id, args.job_type, force_dry_run=args.dry_run)
