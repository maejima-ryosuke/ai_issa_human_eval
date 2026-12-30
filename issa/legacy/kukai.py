from __future__ import annotations

import json
import random
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from issa.adapters.llm_clients import BaseLLMClient
from issa.application.haiku_evaluation import Evaluator, LLMEvaluator
from issa.application.haiku_generation import generate_haiku
from issa.application.prompt_builders import build_haiku_prompt
from issa.application.strategy_generation import (
    build_strategy_update_prompt_for_agent,
    generate_agent_strategy_update,
    generate_rule_comprehension,
)
from issa.domain.agent_strategies import INITIAL_AGENT_STRATEGY
from issa.domain.scoring import (
    cumulative_mean,
    cumulative_ranks,
    cumulative_selection_rate,
    points_for_rank,
)
from issa.domain.strategy_config import StrategyConfig
from issa.legacy.analysis import round_similarity, save_analysis
from issa.legacy.excel_export import export_kukai_results_excel
from issa.legacy.themes import load_kigo, predetermine_themes


class KukaiRun:
    def __init__(
        self,
        client: BaseLLMClient,
        config: StrategyConfig,
        session_dir: str | Path,
        evaluator: Evaluator | None = None,
    ):
        config.validate(len(load_kigo()))
        self.client = client
        self.config = config
        self.session_dir = Path(session_dir)
        self.session_dir.mkdir(parents=True, exist_ok=True)
        self.themes = predetermine_themes(config.rounds, config.theme)
        self.evaluator = evaluator or LLMEvaluator(client, config.evaluator.temperature)
        self.agent_ids = [f"A{i:02d}" for i in range(1, config.agents + 1)]
        self.strategies = {aid: INITIAL_AGENT_STRATEGY for aid in self.agent_ids}
        self.rule_comprehension: dict[str, str] = {}
        self.records: list[dict[str, Any]] = []
        self.evaluator_prompts: list[str] = []
        self._write_manifest()

    def _write_json(self, name: str, value: Any) -> None:
        target = self.session_dir / name
        temporary = target.with_suffix(target.suffix + ".tmp")
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
        temporary.replace(target)

    def _write_manifest(self) -> None:
        frozen = set(self.config.agent_types.frozen)
        frozen_strategies = [
            entry.get("strategy_text", "")
            for record in self.records
            for entry in record.get("agent_strategies", [])
            if entry.get("agent_id") in frozen
        ]
        self._write_json(
            "run.json",
            {
                "version": "2.2",
                "config_snapshot": self.config.snapshot(),
                "evaluation_mode": self.config.scoring.mode,
                "theme_seed": self.config.theme.seed,
                "predetermined_themes": self.themes,
                "agent_types": {
                    "frozen": list(self.config.agent_types.frozen),
                    "updating": [aid for aid in self.agent_ids if aid not in frozen],
                },
                "seed_strategy": INITIAL_AGENT_STRATEGY,
                "frozen_strategy_verification": {
                    "checked_values": len(frozen_strategies),
                    "all_equal_to_seed": all(
                        value == INITIAL_AGENT_STRATEGY for value in frozen_strategies
                    ),
                },
                "evaluator_prompts": self.evaluator_prompts,
                "rule_comprehension": self.rule_comprehension,
                "completed_rounds": len(self.records),
                "strategy_visibility_note": "戦略公開は学習を回すための、現実の句会からの意図的な逸脱である。",
            },
        )

    def check_rule_comprehension(self) -> dict[str, str]:
        if not self.rule_comprehension:
            for aid in self.agent_ids:
                self.rule_comprehension[aid] = generate_rule_comprehension(
                    self.client, self.config, aid
                )
            self._write_manifest()
        return dict(self.rule_comprehension)

    def _shuffle_candidates(
        self, candidates: list[dict[str, Any]], round_number: int
    ) -> list[dict[str, Any]]:
        presented = list(candidates)
        if self.config.evaluator.shuffle_presentation:
            random.Random(f"{self.config.theme.seed}:{round_number}:presentation").shuffle(
                presented
            )
        for no, candidate in enumerate(presented, start=1):
            candidate["presentation_no"] = no
        return presented

    def _write_prompt_comparison(self, record: dict[str, Any]) -> None:
        frozen_id = self.config.agent_types.frozen[0]
        updating_id = next(
            aid for aid in self.agent_ids if aid not in self.config.agent_types.frozen
        )
        prompts = {item["agent_id"]: item["prompt"] for item in record["haiku_prompt_snapshots"]}
        same_strategy_prompt = build_haiku_prompt(
            self.strategies[frozen_id], self.config.haiku_per_agent, updating_id, record["theme"]
        )
        self._write_json(
            "haiku_prompt_comparison.json",
            {
                "round": record["round"],
                "theme": record["theme"],
                "updating": {
                    "agent_id": updating_id,
                    "strategy_text": next(
                        item["strategy_text"]
                        for item in record["agent_strategies"]
                        if item["agent_id"] == updating_id
                    ),
                    "prompt": prompts[updating_id],
                },
                "frozen": {
                    "agent_id": frozen_id,
                    "strategy_text": next(
                        item["strategy_text"]
                        for item in record["agent_strategies"]
                        if item["agent_id"] == frozen_id
                    ),
                    "prompt": prompts[frozen_id],
                },
                "same_template_when_strategy_is_equal": same_strategy_prompt == prompts[frozen_id],
            },
        )

    def run_round(self, progress: Callable[[str], None] | None = None) -> dict[str, Any]:
        if len(self.records) >= self.config.rounds:
            raise RuntimeError("Configured run is already complete.")
        if not self.rule_comprehension:
            self.check_rule_comprehension()
        round_number = len(self.records) + 1
        theme = self.themes[round_number - 1]
        candidates: list[dict[str, Any]] = []
        haiku_prompts: list[dict[str, str]] = []
        for aid in self.agent_ids:
            if progress:
                progress(f"Round {round_number}: {aid} generating")
            operation = f"generate_haiku_{aid}"
            prompt = build_haiku_prompt(
                self.strategies[aid], self.config.haiku_per_agent, aid, theme
            )
            agent_type = "frozen" if aid in self.config.agent_types.frozen else "updating"
            haiku_prompts.append({"agent_id": aid, "agent_type": agent_type, "prompt": prompt})
            output = generate_haiku(
                self.client,
                self.strategies[aid],
                self.config.haiku_per_agent,
                aid,
                operation,
                theme,
            )
            for index, haiku in enumerate(output, start=1):
                candidates.append(
                    {
                        "candidate_id": f"r{round_number:03d}_{aid}_h{index:02d}",
                        "round": round_number,
                        "agent_id": aid,
                        "strategy_text": self.strategies[aid],
                        "haiku_index": index,
                        "agent_type": agent_type,
                        "strategy_updated": agent_type == "updating",
                        "haiku": haiku,
                        "presentation_no": None,
                        "rank": None,
                        "haiku_points": 0,
                    }
                )
        presented = self._shuffle_candidates(candidates, round_number)
        evaluation = self.evaluator.evaluate(
            theme, [item["haiku"] for item in presented], self.config.scoring
        )
        selection_mode = self.config.scoring.mode == "selection"
        evaluator_prompt = getattr(self.evaluator, "last_prompt", "")
        self.evaluator_prompts.append(evaluator_prompt)
        by_no = {candidate["presentation_no"]: candidate for candidate in presented}
        for item in evaluation:
            candidate = by_no[item["no"]]
            if selection_mode:
                candidate["selected"] = item["selected"]
                candidate["haiku_points"] = int(item["selected"])
            else:
                candidate["rank"] = item["rank"]
                candidate["haiku_points"] = points_for_rank(
                    item["rank"], self.config.scoring.points
                )

        prior_and_draft = [*self.records]
        record: dict[str, Any] = {
            "round": round_number,
            "timestamp": datetime.now().isoformat(timespec="seconds"),
            "theme": theme,
            "agent_strategies": [
                {
                    "agent_id": aid,
                    "agent_type": "frozen" if aid in self.config.agent_types.frozen else "updating",
                    "strategy_updated": aid not in self.config.agent_types.frozen,
                    "strategy_text": self.strategies[aid],
                }
                for aid in self.agent_ids
            ],
            "candidates": candidates,
            "presentation_mapping": [
                {
                    "presentation_no": c["presentation_no"],
                    "agent_id": c["agent_id"],
                    "candidate_id": c["candidate_id"],
                    "haiku": c["haiku"],
                }
                for c in sorted(presented, key=lambda item: item["presentation_no"])
            ],
            "evaluation_mode": self.config.scoring.mode,
            "haiku_prompt_snapshots": haiku_prompts,
            "evaluator_prompt_snapshot": evaluator_prompt,
        }
        record["selections" if selection_mode else "ranking"] = evaluation
        prior_and_draft.append(record)
        ranks = (
            cumulative_ranks(prior_and_draft, self.agent_ids, self.config.scoring)
            if not selection_mode
            else {}
        )
        agent_results = []
        for aid in self.agent_ids:
            own = [c for c in candidates if c["agent_id"] == aid]
            round_points = sum(c["haiku_points"] for c in own)
            avg = cumulative_mean(prior_and_draft, aid, self.config.scoring.points)
            agent_type = "frozen" if aid in self.config.agent_types.frozen else "updating"
            result = {
                "agent_id": aid,
                "agent_type": agent_type,
                "strategy_updated": agent_type == "updating",
                "round_points": round_points,
                "cumulative_mean": avg,
            }
            if selection_mode:
                result.update(
                    {
                        "selected_count": round_points,
                        "cumulative_selection_rate": cumulative_selection_rate(
                            prior_and_draft, aid
                        ),
                    }
                )
            else:
                result["cumulative_rank"] = ranks[aid]
            agent_results.append(result)
            for candidate in own:
                candidate.update(
                    {
                        key: value
                        for key, value in result.items()
                        if key not in {"agent_id", "agent_type", "strategy_updated"}
                    }
                )
        record["agent_results"] = agent_results
        record["similarity"] = round_similarity(candidates)

        strategy_prompts = []
        next_strategies = {}
        for aid in self.agent_ids:
            if aid in self.config.agent_types.frozen:
                next_strategies[aid] = INITIAL_AGENT_STRATEGY
                continue
            if progress:
                progress(f"Round {round_number}: {aid} updating strategy")
            prompt = build_strategy_update_prompt_for_agent(
                prior_and_draft,
                aid,
                self.config.scoring.ranked_positions,
                self.config,
                self.config.agents,
            )
            strategy_prompts.append({"agent_id": aid, "prompt": prompt})
            next_strategies[aid] = generate_agent_strategy_update(
                self.client,
                prior_and_draft,
                aid,
                self.config.scoring.ranked_positions,
                f"generate_strategy_{aid}",
                self.config,
                self.config.agents,
            )
        record["strategy_prompt_snapshots"] = strategy_prompts
        record["next_agent_strategies"] = [
            {
                "agent_id": aid,
                "agent_type": "frozen" if aid in self.config.agent_types.frozen else "updating",
                "strategy_updated": aid not in self.config.agent_types.frozen,
                "strategy_text": next_strategies[aid],
            }
            for aid in self.agent_ids
        ]
        self.records.append(record)
        self.strategies = next_strategies
        self._write_json(f"round_{round_number:03d}.json", record)
        self._write_manifest()
        save_analysis(self.session_dir, self.records, self.config)
        if len(self.records) == self.config.rounds:
            export_kukai_results_excel(self.session_dir, self.records)
            comparison_record = self.records[1] if len(self.records) > 1 else self.records[0]
            self._write_prompt_comparison(comparison_record)
        return record

    def run_all(self, progress: Callable[[str], None] | None = None) -> list[dict[str, Any]]:
        self.check_rule_comprehension()
        while len(self.records) < self.config.rounds:
            self.run_round(progress)
        return list(self.records)
