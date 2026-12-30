from __future__ import annotations

import json
import re
from abc import ABC, abstractmethod
from typing import Any, Callable

from issa.application.ports import TextGenerator
from issa.application.prompt_builders import (
    build_evaluation_prompt,
    build_evaluation_system_prompt,
)
from issa.domain.strategy_config import ScoringConfig


def _extract_json(text: str) -> dict[str, Any]:
    match = re.search(r"\{.*\}", text, re.DOTALL)
    if not match:
        raise ValueError("Evaluator response did not contain JSON.")
    return json.loads(match.group())


def validate_ranking(
    ranking: list[dict[str, int]], candidate_count: int, config: ScoringConfig
) -> list[dict[str, int]]:
    if len(ranking) != config.ranked_positions:
        raise ValueError(f"Expected {config.ranked_positions} ranked haiku, got {len(ranking)}.")
    numbers = [int(item["no"]) for item in ranking]
    ranks = [int(item["rank"]) for item in ranking]
    if len(set(numbers)) != len(numbers) or any(no < 1 or no > candidate_count for no in numbers):
        raise ValueError("Presentation numbers must be unique and in range.")
    if ranks != sorted(ranks):
        raise ValueError("Ranking must be ordered by rank.")
    if config.tie_policy == "strict":
        if ranks != list(range(1, config.ranked_positions + 1)):
            raise ValueError("Strict ranking must contain each rank exactly once.")
    else:
        index = 0
        while index < len(ranks):
            rank = ranks[index]
            if rank != index + 1:
                raise ValueError("Allowed ties must use competition ranking (1,1,3...).")
            index += ranks.count(rank)
    return [{"rank": int(item["rank"]), "no": int(item["no"])} for item in ranking]


def parse_ranking(text: str, candidate_count: int, config: ScoringConfig) -> list[dict[str, int]]:
    data = _extract_json(text)
    raw = data.get("ranking")
    if not isinstance(raw, list):
        raise ValueError("Evaluator JSON requires a ranking array.")
    return validate_ranking(raw, candidate_count, config)


def validate_selections(selections: Any, candidate_count: int) -> list[dict[str, Any]]:
    if not isinstance(selections, list) or len(selections) != candidate_count:
        raise ValueError("Selections must include every presented haiku exactly once.")
    for item in selections:
        if (
            not isinstance(item, dict)
            or type(item.get("no")) is not int
            or type(item.get("selected")) is not bool
        ):
            raise ValueError("Each selection requires an integer no and a boolean selected.")
    if {item["no"] for item in selections} != set(range(1, candidate_count + 1)):
        raise ValueError("Presentation numbers must be unique and cover all presented haiku.")
    return sorted(
        [{"no": item["no"], "selected": item["selected"]} for item in selections],
        key=lambda item: item["no"],
    )


def parse_selections(text: str, candidate_count: int) -> list[dict[str, Any]]:
    return validate_selections(_extract_json(text).get("selections"), candidate_count)


class Evaluator(ABC):
    def evaluate(
        self, theme: str, presented_haiku: list[str], config: ScoringConfig
    ) -> list[dict[str, Any]]:
        if config.mode == "selection":
            return self.select(theme, presented_haiku)
        return self.rank(theme, presented_haiku, config)

    def select(self, theme: str, presented_haiku: list[str]) -> list[dict[str, Any]]:
        raise NotImplementedError

    @abstractmethod
    def rank(
        self, theme: str, presented_haiku: list[str], config: ScoringConfig
    ) -> list[dict[str, int]]:
        raise NotImplementedError


class LLMEvaluator(Evaluator):
    def __init__(self, client: TextGenerator, temperature: float = 0.0):
        self.client = client
        self.temperature = temperature
        self.last_prompt = ""

    def select(self, theme: str, presented_haiku: list[str]) -> list[dict[str, Any]]:
        user_prompt = build_evaluation_prompt(
            presented_haiku, theme=theme, evaluation_mode="selection"
        )
        system_prompt = build_evaluation_system_prompt()
        self.last_prompt = f"# System\n\n{system_prompt}\n\n# User\n\n{user_prompt}"
        last_error = None
        for _ in range(3):
            text = self.client.generate_text(
                user_prompt,
                instructions=system_prompt,
                operation="generate_selections",
                temperature=self.temperature,
                max_output_tokens=max(1200, len(presented_haiku) * 24 + 200),
            )
            try:
                return parse_selections(text, len(presented_haiku))
            except (ValueError, TypeError) as exc:
                last_error = ValueError(str(exc))
        raise last_error or ValueError("Unable to parse evaluator selections.")

    def rank(
        self, theme: str, presented_haiku: list[str], config: ScoringConfig
    ) -> list[dict[str, int]]:
        user_prompt = build_evaluation_prompt(
            presented_haiku,
            selected_count=config.ranked_positions,
            theme=theme,
            tie_policy=config.tie_policy,
            evaluation_mode="ranking",
        )
        system_prompt = build_evaluation_system_prompt()
        self.last_prompt = f"# System\n\n{system_prompt}\n\n# User\n\n{user_prompt}"
        last_error: ValueError | None = None
        for _ in range(3):
            text = self.client.generate_text(
                user_prompt,
                instructions=system_prompt,
                operation="generate_ranking",
                temperature=self.temperature,
                max_output_tokens=1200,
            )
            try:
                return parse_ranking(text, len(presented_haiku), config)
            except (ValueError, json.JSONDecodeError) as exc:
                last_error = ValueError(str(exc))
        raise last_error or ValueError("Unable to parse evaluator ranking.")


class HumanEvaluator(Evaluator):
    """UI/CLI-neutral human adapter. The callback receives the same blind prompt."""

    def __init__(self, input_callback: Callable[[str], str | list[dict[str, Any]]]):
        self.input_callback = input_callback
        self.last_prompt = ""

    def select(self, theme: str, presented_haiku: list[str]) -> list[dict[str, Any]]:
        user_prompt = build_evaluation_prompt(
            presented_haiku, theme=theme, evaluation_mode="selection"
        )
        self.last_prompt = (
            f"# System\n\n{build_evaluation_system_prompt()}\n\n# User\n\n{user_prompt}"
        )
        result = self.input_callback(self.last_prompt)
        if isinstance(result, str):
            return parse_selections(result, len(presented_haiku))
        return validate_selections(result, len(presented_haiku))

    def rank(
        self, theme: str, presented_haiku: list[str], config: ScoringConfig
    ) -> list[dict[str, int]]:
        user_prompt = build_evaluation_prompt(
            presented_haiku,
            selected_count=config.ranked_positions,
            theme=theme,
            tie_policy=config.tie_policy,
            evaluation_mode="ranking",
        )
        self.last_prompt = (
            f"# System\n\n{build_evaluation_system_prompt()}\n\n# User\n\n{user_prompt}"
        )
        result = self.input_callback(self.last_prompt)
        if isinstance(result, str):
            return parse_ranking(result, len(presented_haiku), config)
        return validate_ranking(result, len(presented_haiku), config)


def generate_evaluations(
    client: TextGenerator,
    haiku_list: list[str],
    strategy=None,
    include_comments: bool = False,
    selected_count: int = 10,
    operation: str = "generate_ranking",
    theme: str | None = None,
    tie_policy: str = "strict",
) -> list[dict[str, Any]]:
    """Compatibility wrapper returning one evaluation row per presented haiku."""
    _ = strategy, include_comments, operation
    selections = LLMEvaluator(client).select(theme or "未指定", haiku_list)
    selected_by_no = {item["no"]: item["selected"] for item in selections}
    return [
        {
            "haiku": haiku,
            "rating": int(selected_by_no[no]),
            "selected": selected_by_no[no],
            "rank": None,
            "comment": "",
        }
        for no, haiku in enumerate(haiku_list, start=1)
    ]
