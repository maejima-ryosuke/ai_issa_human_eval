from __future__ import annotations

from math import sqrt
from statistics import mean
from typing import Any

from issa.domain.strategy_config import DEFAULT_RANK_POINTS, ScoringConfig


def points_for_rank(rank: int | None, rank_points: dict[int, int] | list[int] | None = None) -> int:
    if rank is None or rank < 1:
        return 0
    table = rank_points if rank_points is not None else DEFAULT_RANK_POINTS
    if isinstance(table, list):
        return table[rank - 1] if rank <= len(table) else 0
    return table.get(rank, 0)


def agent_round_points(record: dict[str, Any], agent_id: str | int, rank_points=None) -> int:
    wanted = normalize_agent_id(agent_id)
    return sum(
        int(candidate["selected"])
        if "selected" in candidate
        else points_for_rank(candidate.get("rank"), rank_points)
        for candidate in record.get("candidates", [])
        if normalize_agent_id(candidate.get("agent_id")) == wanted
    )


def agent_round_selected_count(record: dict[str, Any], agent_id: str | int) -> int:
    wanted = normalize_agent_id(agent_id)
    return sum(
        1
        for candidate in record.get("candidates", [])
        if normalize_agent_id(candidate.get("agent_id")) == wanted and candidate_selected(candidate)
    )


def candidate_selected(candidate: dict[str, Any]) -> bool:
    return (
        bool(candidate["selected"])
        if "selected" in candidate
        else candidate.get("rank") is not None
    )


def cumulative_selection_rate(records: list[dict[str, Any]], agent_id: str | int) -> float:
    wanted = normalize_agent_id(agent_id)
    own = [
        candidate
        for record in records
        for candidate in record.get("candidates", [])
        if normalize_agent_id(candidate.get("agent_id")) == wanted
    ]
    return sum(candidate_selected(candidate) for candidate in own) / len(own) if own else 0.0


def normalize_agent_id(agent_id: str | int | None) -> str:
    if isinstance(agent_id, str) and agent_id.startswith("A"):
        return f"A{int(agent_id[1:]):02d}"
    return f"A{int(agent_id):02d}"


def cumulative_points(records: list[dict[str, Any]], agent_id: str | int, rank_points=None) -> int:
    return sum(agent_round_points(record, agent_id, rank_points) for record in records)


def cumulative_mean(records: list[dict[str, Any]], agent_id: str | int, rank_points=None) -> float:
    return cumulative_points(records, agent_id, rank_points) / len(records) if records else 0.0


def aggregate_score(
    records: list[dict[str, Any]], agent_id: str | int, config: ScoringConfig
) -> float:
    values = [agent_round_points(record, agent_id, config.points) for record in records]
    if not values:
        return 0.0
    if config.aggregate == "sum":
        return float(sum(values))
    if config.aggregate == "max":
        return float(max(values))
    return float(mean(values))


def all_agents_cumulative_points(records, agent_ids, rank_points=None) -> dict:
    return {agent_id: cumulative_points(records, agent_id, rank_points) for agent_id in agent_ids}


def round_points_distribution(record, agent_ids, rank_points=None) -> dict[int, int]:
    result: dict[int, int] = {}
    for agent_id in agent_ids:
        value = agent_round_points(record, agent_id, rank_points)
        result[value] = result.get(value, 0) + 1
    return result


def own_rank(scores: dict[Any, float], agent_id: Any) -> int:
    ordered = sorted(scores, key=lambda key: (-scores[key], normalize_agent_id(key)))
    return ordered.index(agent_id) + 1


def cumulative_ranks(
    records: list[dict[str, Any]], agent_ids: list[str], config: ScoringConfig
) -> dict[str, int]:
    scores = {agent_id: aggregate_score(records, agent_id, config) for agent_id in agent_ids}
    ordered = sorted(agent_ids, key=lambda aid: (-scores[aid], aid))
    return {agent_id: index for index, agent_id in enumerate(ordered, start=1)}


def score_slope(values: list[float]) -> float:
    if len(values) < 2:
        return 0.0
    xs = list(range(1, len(values) + 1))
    x_bar, y_bar = mean(xs), mean(values)
    denominator = sum((x - x_bar) ** 2 for x in xs)
    return sum((x - x_bar) * (y - y_bar) for x, y in zip(xs, values)) / denominator


def population_stddev(values: list[float]) -> float:
    if not values:
        return 0.0
    avg = mean(values)
    return sqrt(sum((value - avg) ** 2 for value in values) / len(values))
