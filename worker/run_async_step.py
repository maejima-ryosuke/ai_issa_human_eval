"""
GitHub Actions から非同期起動されるワーカー（haiku_loop 統合版）。
- 既存の llm.llm_clients / services.haiku_generation / services.strategy_generation を直接利用。
- 仕様書 3.1〜3.3（10体×4句=40句、B固定 vs D毎回見直し、最終評価はB40+D40を各俳人2句ずつ2組へ分割）を実装。
- dry_run=True の実験ではLLM APIを呼ばずに模擬句・模擬方針で全工程を検証可能。
"""

from __future__ import annotations

import argparse
import os
import random
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

# リポジトリルートを sys.path に追加
ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from llm.llm_clients import AnthropicLLMClient, BaseLLMClient, OpenAILLMClient
from services.agent_strategies import INITIAL_AGENT_STRATEGY
from services.haiku_generation import generate_haiku
from services.strategy_config import PeerVisibilityConfig, ScoringConfig, StrategyConfig
from services.strategy_generation import generate_agent_strategy_update

AGENT_COUNT = 10
HAIKU_PER_AGENT = 4
POET_IDS = [f"A{i:02d}" for i in range(1, AGENT_COUNT + 1)]


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def get_supabase():
    from supabase import create_client

    return create_client(
        os.environ["SUPABASE_URL"],
        os.environ["SUPABASE_SERVICE_ROLE_KEY"],
    )


class DryRunLLMClient(BaseLLMClient):
    """APIを呼ばずに模擬データで全工程テストを行うためのクライアント。"""

    def __init__(self, model: str = "dry-run"):
        super().__init__("DryRun", model)

    def generate_text(
        self,
        user_input: str,
        *,
        instructions: str | None = None,
        operation: str = "generate_text",
        max_output_tokens: int = 1500,
        temperature: float | None = None,
    ) -> str:
        started_at = now_iso()
        if operation.startswith("generate_haiku"):
            lines = [f"冬の風 模擬{operation[-3:]} 第{i + 1}句" for i in range(HAIKU_PER_AGENT)]
            text = "\n".join(lines)
        else:
            text = f"模擬更新方針（{operation}）: 具体的な季語の描写と余韻を重視して詠む。"
        self._store_call_info(
            operation=operation,
            started_at=started_at,
            temperature=temperature,
            output_text=text,
            input_tokens=0,
            output_tokens=0,
        )
        return text


def build_llm_client(provider: str, model_id: str, dry_run: bool) -> BaseLLMClient:
    if dry_run:
        return DryRunLLMClient(model=f"dry-run:{model_id}")
    if provider == "Anthropic":
        return AnthropicLLMClient(model=model_id)
    return OpenAILLMClient(model=model_id)


def build_exp01_strategy_config() -> StrategyConfig:
    return StrategyConfig(
        agents=AGENT_COUNT,
        haiku_per_agent=HAIKU_PER_AGENT,
        rounds=3,
        scoring=ScoringConfig(mode="selection", ranked_positions=5),
        peer_visibility=PeerVisibilityConfig(ranking_table=True, strategy_table=True, haiku=True),
        own_history_rounds=10,
    )


def count_duplicates(texts: list[str]) -> int:
    return len(texts) - len(set(texts))


def _record_usage(client: BaseLLMClient, totals: dict[str, int]) -> None:
    usage = client.get_last_call_info().get("usage", {})
    totals["input_tokens"] += int(usage.get("input_tokens", 0) or 0)
    totals["output_tokens"] += int(usage.get("output_tokens", 0) or 0)


def build_review_records_for_update(sb: Any, experiment_id: str, up_to_round: int) -> list[dict[str, Any]]:
    """
    Supabaseに保存された見直し回（purpose='review'）の候補・確定票・作句方針を、
    haiku_loop の generate_agent_strategy_update() が期待する records 形式へ変換する。
    """
    sets = (
        sb.table("selection_sets")
        .select("*")
        .eq("experiment_id", experiment_id)
        .eq("purpose", "review")
        .lte("round_no", up_to_round)
        .order("round_no")
        .execute()
        .data
    )
    all_candidates = (
        sb.table("candidates")
        .select("*")
        .eq("experiment_id", experiment_id)
        .execute()
        .data
    )
    cand_by_id = {c["id"]: c for c in all_candidates}

    all_policies = (
        sb.table("policy_versions")
        .select("*")
        .eq("experiment_id", experiment_id)
        .eq("condition", "D")
        .execute()
        .data
    )
    pol_by_id = {p["id"]: p for p in all_policies}

    records: list[dict[str, Any]] = []
    for ss in sets:
        vote_rows = (
            sb.table("votes")
            .select("*")
            .eq("selection_set_id", ss["id"])
            .eq("status", "finalized")
            .execute()
            .data
        )
        if not vote_rows:
            continue
        vote = vote_rows[0]
        adopted = {vote["tokusen_candidate_id"], *(vote.get("namisen_candidate_ids") or [])}

        cand_entries = []
        strategy_map: dict[str, str] = {}
        for pos, cid in enumerate(ss["display_order"], start=1):
            c = cand_by_id[cid]
            aid = c["poet_id"]
            if aid not in strategy_map and c.get("policy_version_id") in pol_by_id:
                strategy_map[aid] = pol_by_id[c["policy_version_id"]]["policy_text"]
            cand_entries.append(
                {
                    "presentation_no": pos,
                    "agent_id": aid,
                    "haiku": c["haiku_text"],
                    "selected": cid in adopted,
                    "is_tokusen": cid == vote["tokusen_candidate_id"],
                }
            )

        agent_strategies = [
            {"agent_id": aid, "strategy_text": strategy_map.get(aid, INITIAL_AGENT_STRATEGY)}
            for aid in POET_IDS
        ]
        records.append(
            {
                "round": ss["round_no"],
                "theme": ss["kigo"],
                "candidates": cand_entries,
                "agent_strategies": agent_strategies,
            }
        )
    return records


def run_job(experiment_id: str, job_type: str, sb: Any | None = None, force_dry_run: bool = False) -> None:
    sb = sb or get_supabase()
    t0 = time.time()
    token_totals = {"input_tokens": 0, "output_tokens": 0}

    exp = sb.table("experiments").select("*").eq("id", experiment_id).single().execute().data

    # べき等性チェック: waiting_vote や completed の状態なら二重起動しない
    if exp["status"] not in ("generating", "updating", "error"):
        print(f"Skip: experiment {experiment_id} status is {exp['status']}")
        return

    dry_run = force_dry_run or bool(exp.get("dry_run", False))
    client = build_llm_client(exp.get("provider", "OpenAI"), exp["model_id"], dry_run=dry_run)
    config = build_exp01_strategy_config()

    log = (
        sb.table("execution_logs")
        .insert(
            {
                "experiment_id": experiment_id,
                "job_type": job_type,
                "status": "running",
                "model_id": f"{exp.get('provider', 'OpenAI')}:{exp['model_id']}{':dry_run' if dry_run else ''}",
                "github_run_id": os.environ.get("GITHUB_RUN_ID"),
            }
        )
        .execute()
        .data[0]
    )

    try:
        rng = random.Random(int(exp["random_seed"]) + int(exp["current_round"]))

        if job_type == "generate_initial":
            # 既に第1回の選句組が存在すれば再利用（再実行時の重複生成防止）
            existing = (
                sb.table("selection_sets")
                .select("id")
                .eq("experiment_id", experiment_id)
                .eq("round_no", 1)
                .execute()
                .data
            )
            if not existing:
                kigo = exp["review_kigo"][0]
                candidate_ids: list[str] = []
                candidate_texts: list[str] = []

                for idx, poet_id in enumerate(POET_IDS, start=1):
                    # B・D 同一の初期作句方針（v0）を保存
                    pv_d = None
                    for cond in ("B", "D"):
                        pv = (
                            sb.table("policy_versions")
                            .insert(
                                {
                                    "experiment_id": experiment_id,
                                    "poet_id": poet_id,
                                    "condition": cond,
                                    "version_no": 0,
                                    "policy_text": INITIAL_AGENT_STRATEGY,
                                }
                            )
                            .execute()
                            .data[0]
                        )
                        if cond == "D":
                            pv_d = pv

                    haikus = generate_haiku(
                        client,
                        strategy=INITIAL_AGENT_STRATEGY or None,
                        count=HAIKU_PER_AGENT,
                        agent_id=idx,
                        operation=f"generate_haiku_r1_{poet_id}",
                        theme=kigo,
                    )
                    _record_usage(client, token_totals)

                    for text in haikus:
                        c = (
                            sb.table("candidates")
                            .insert(
                                {
                                    "experiment_id": experiment_id,
                                    "round_no": 1,
                                    "kigo": kigo,
                                    "condition": "D",
                                    "poet_id": poet_id,
                                    "policy_version_id": pv_d["id"],
                                    "haiku_text": text,
                                }
                            )
                            .execute()
                            .data[0]
                        )
                        candidate_ids.append(c["id"])
                        candidate_texts.append(text)

                rng.shuffle(candidate_ids)
                sb.table("selection_sets").insert(
                    {
                        "experiment_id": experiment_id,
                        "round_no": 1,
                        "purpose": "review",
                        "kigo": kigo,
                        "compared_conditions": ["D"],
                        "display_order": candidate_ids,
                        "duplicate_count": count_duplicates(candidate_texts),
                        "published_at": now_iso(),
                    }
                ).execute()
            next_round = 1

        elif job_type == "update_and_next":
            cur_round = int(exp["current_round"])
            next_round = cur_round + 1
            records = build_review_records_for_update(sb, experiment_id, up_to_round=cur_round)
            if not records:
                raise ValueError(f"No finalized review vote found up to round {cur_round}.")

            prev_set = (
                sb.table("selection_sets")
                .select("*")
                .eq("experiment_id", experiment_id)
                .eq("round_no", cur_round)
                .single()
                .execute()
                .data
            )
            prev_vote = (
                sb.table("votes")
                .select("*")
                .eq("selection_set_id", prev_set["id"])
                .eq("status", "finalized")
                .single()
                .execute()
                .data
            )

            # 条件Dの全10体の作句方針を更新（既に該当版が保存済みなら再利用）
            new_d_policies: dict[str, dict[str, Any]] = {}
            for poet_id in POET_IDS:
                existing_pv = (
                    sb.table("policy_versions")
                    .select("*")
                    .eq("experiment_id", experiment_id)
                    .eq("poet_id", poet_id)
                    .eq("condition", "D")
                    .eq("version_no", cur_round)
                    .execute()
                    .data
                )
                if existing_pv:
                    new_d_policies[poet_id] = existing_pv[0]
                    continue

                updated_text = generate_agent_strategy_update(
                    client,
                    records=records,
                    agent_id=poet_id,
                    selected_count=5,
                    operation=f"generate_strategy_r{cur_round}_{poet_id}",
                    config=config,
                    agent_count=AGENT_COUNT,
                )
                _record_usage(client, token_totals)

                new_pv = (
                    sb.table("policy_versions")
                    .insert(
                        {
                            "experiment_id": experiment_id,
                            "poet_id": poet_id,
                            "condition": "D",
                            "version_no": cur_round,
                            "policy_text": updated_text,
                            "source_vote_id": prev_vote["id"],
                            "source_set_id": prev_set["id"],
                        }
                    )
                    .execute()
                    .data[0]
                )
                new_d_policies[poet_id] = new_pv

            if next_round <= len(exp["review_kigo"]):
                # 次の見直し回（40句）を生成
                kigo = exp["review_kigo"][next_round - 1]
                candidate_ids = []
                candidate_texts = []
                for idx, poet_id in enumerate(POET_IDS, start=1):
                    pv = new_d_policies[poet_id]
                    haikus = generate_haiku(
                        client,
                        strategy=pv["policy_text"] or None,
                        count=HAIKU_PER_AGENT,
                        agent_id=idx,
                        operation=f"generate_haiku_r{next_round}_{poet_id}",
                        theme=kigo,
                    )
                    _record_usage(client, token_totals)
                    for text in haikus:
                        c = (
                            sb.table("candidates")
                            .insert(
                                {
                                    "experiment_id": experiment_id,
                                    "round_no": next_round,
                                    "kigo": kigo,
                                    "condition": "D",
                                    "poet_id": poet_id,
                                    "policy_version_id": pv["id"],
                                    "haiku_text": text,
                                }
                            )
                            .execute()
                            .data[0]
                        )
                        candidate_ids.append(c["id"])
                        candidate_texts.append(text)

                rng.shuffle(candidate_ids)
                sb.table("selection_sets").insert(
                    {
                        "experiment_id": experiment_id,
                        "round_no": next_round,
                        "purpose": "review",
                        "kigo": kigo,
                        "compared_conditions": ["D"],
                        "display_order": candidate_ids,
                        "duplicate_count": count_duplicates(candidate_texts),
                        "published_at": now_iso(),
                    }
                ).execute()
            else:
                # 最終評価: 見直し未使用の兼題で B(40句) + D(40句) を生成し、
                # 各AI俳人の4句を2句ずつ組1・組2へ割り当てて40句組を2つ作成（仕様書 3.3）
                kigo = exp["final_kigo"]
                set1_ids: list[str] = []
                set2_ids: list[str] = []
                set1_texts: list[str] = []
                set2_texts: list[str] = []

                for cond in ("B", "D"):
                    for idx, poet_id in enumerate(POET_IDS, start=1):
                        pv = (
                            sb.table("policy_versions")
                            .select("*")
                            .eq("experiment_id", experiment_id)
                            .eq("poet_id", poet_id)
                            .eq("condition", cond)
                            .order("version_no", desc=True)
                            .limit(1)
                            .execute()
                            .data[0]
                        )
                        haikus = generate_haiku(
                            client,
                            strategy=pv["policy_text"] or None,
                            count=HAIKU_PER_AGENT,
                            agent_id=idx,
                            operation=f"generate_haiku_final_{cond}_{poet_id}",
                            theme=kigo,
                        )
                        _record_usage(client, token_totals)
                        created_ids = []
                        for text in haikus:
                            c = (
                                sb.table("candidates")
                                .insert(
                                    {
                                        "experiment_id": experiment_id,
                                        "round_no": next_round,
                                        "kigo": kigo,
                                        "condition": cond,
                                        "poet_id": poet_id,
                                        "policy_version_id": pv["id"],
                                        "haiku_text": text,
                                    }
                                )
                                .execute()
                                .data[0]
                            )
                            created_ids.append(c["id"])

                        set1_ids.extend(created_ids[:2])
                        set2_ids.extend(created_ids[2:])
                        set1_texts.extend(haikus[:2])
                        set2_texts.extend(haikus[2:])

                rng.shuffle(set1_ids)
                rng.shuffle(set2_ids)
                for offset, (ids, texts) in enumerate([(set1_ids, set1_texts), (set2_ids, set2_texts)]):
                    sb.table("selection_sets").insert(
                        {
                            "experiment_id": experiment_id,
                            "round_no": next_round + offset,
                            "purpose": "final",
                            "kigo": kigo,
                            "compared_conditions": ["B", "D"],
                            "display_order": ids,
                            "duplicate_count": count_duplicates(texts),
                            "published_at": now_iso(),
                        }
                    ).execute()
        else:
            raise ValueError(f"Unsupported job_type: {job_type}")

        sb.table("experiments").update(
            {"status": "waiting_vote", "current_round": next_round, "updated_at": now_iso()}
        ).eq("id", experiment_id).execute()

        sb.table("execution_logs").update(
            {
                "status": "succeeded",
                "input_tokens": token_totals["input_tokens"],
                "output_tokens": token_totals["output_tokens"],
                "duration_ms": int((time.time() - t0) * 1000),
                "finished_at": now_iso(),
            }
        ).eq("id", log["id"]).execute()

    except Exception as exc:
        sb.table("experiments").update({"status": "error", "updated_at": now_iso()}).eq(
            "id", experiment_id
        ).execute()
        sb.table("execution_logs").update(
            {
                "status": "failed",
                "input_tokens": token_totals["input_tokens"],
                "output_tokens": token_totals["output_tokens"],
                "error_message": str(exc)[:1000],
                "duration_ms": int((time.time() - t0) * 1000),
                "finished_at": now_iso(),
            }
        ).eq("id", log["id"]).execute()
        raise


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--experiment-id", required=True)
    parser.add_argument("--job-type", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    run_job(args.experiment_id, args.job_type, force_dry_run=args.dry_run)
