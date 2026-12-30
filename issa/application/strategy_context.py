from __future__ import annotations

from typing import Any

from issa.domain.scoring import (
    agent_round_points,
    candidate_selected,
    cumulative_mean,
    cumulative_ranks,
    cumulative_selection_rate,
    normalize_agent_id,
    points_for_rank,
)
from issa.domain.strategy_config import StrategyConfig


def build_pseudonym_map(agent_count: int) -> dict[int, str]:
    return {agent_id: f"A{agent_id:02d}" for agent_id in range(1, agent_count + 1)}


def build_ranking_table(record: dict[str, Any], config: StrategyConfig) -> str | None:
    if not config.peer_visibility.ranking_table:
        return None
    if config.scoring.mode == "selection":
        headers = ["採否"] + (["句"] if config.peer_visibility.haiku else []) + ["エージェントID"]
        rows = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
        for candidate in sorted(
            record.get("candidates", []), key=lambda c: c.get("presentation_no") or 0
        ):
            cells = ["採る" if candidate_selected(candidate) else "採らない"]
            if config.peer_visibility.haiku:
                cells.append(str(candidate.get("haiku", "")))
            cells.append(normalize_agent_id(candidate.get("agent_id")))
            rows.append("| " + " | ".join(cells) + " |")
        return "\n".join(rows)
    headers = (
        ["順位"] + (["句"] if config.peer_visibility.haiku else []) + ["エージェントID", "得点"]
    )
    rows = ["| " + " | ".join(headers) + " |", "| " + " | ".join(["---"] * len(headers)) + " |"]
    ordered = sorted(
        record.get("candidates", []),
        key=lambda c: (c.get("rank") is None, c.get("rank") or 999, c.get("presentation_no", 999)),
    )
    for candidate in ordered:
        rank = candidate.get("rank")
        cells = [str(rank) if rank is not None else "選外"]
        if config.peer_visibility.haiku:
            cells.append(str(candidate.get("haiku", "")))
        cells.extend(
            [
                normalize_agent_id(candidate.get("agent_id")),
                str(points_for_rank(rank, config.scoring.points)),
            ]
        )
        rows.append("| " + " | ".join(cells) + " |")
    return "\n".join(rows)


def build_strategy_table(records: list[dict[str, Any]], config: StrategyConfig) -> str | None:
    if not config.peer_visibility.strategy_table or not records:
        return None
    record = records[-1]
    selection_mode = config.scoring.mode == "selection"
    rows = [
        "| エージェントID | 作句方針 | 採用句数 | 累積採用率 |"
        if selection_mode
        else "| エージェントID | 作句方針 | ラウンド得点 | 累積平均 |",
        "| --- | --- | ---: | ---: |",
    ]
    hidden_haiku = (
        [candidate.get("haiku", "") for item in records for candidate in item.get("candidates", [])]
        if not config.peer_visibility.haiku
        else []
    )
    for entry in record.get("agent_strategies", []):
        aid = normalize_agent_id(entry.get("agent_id"))
        strategy = str(entry.get("strategy_text", entry.get("strategy", ""))).replace("\n", "<br>")
        for haiku in hidden_haiku:
            if haiku:
                strategy = strategy.replace(haiku, "[句本文非公開]")
        metric = (
            f"{cumulative_selection_rate(records, aid):.1%}"
            if selection_mode
            else f"{cumulative_mean(records, aid, config.scoring.points):.2f}"
        )
        rows.append(
            f"| {aid} | {strategy} | {agent_round_points(record, aid, config.scoring.points)} | {metric} |"
        )
    return "\n".join(rows)


def build_own_history(
    records: list[dict[str, Any]],
    agent_id: str | int,
    *_,
    config: StrategyConfig | None = None,
    **__,
) -> str:
    config = config or StrategyConfig()
    aid = normalize_agent_id(agent_id)
    if not records:
        return "記録はまだありません。"
    lines = []
    history_start = max(0, len(records) - config.own_history_rounds)
    for index, record in enumerate(records[history_start:], start=history_start + 1):
        prefix = records[:index]
        selection_mode = config.scoring.mode == "selection"
        ranks = (
            cumulative_ranks(
                prefix, [f"A{i:02d}" for i in range(1, config.agents + 1)], config.scoring
            )
            if not selection_mode
            else {}
        )
        strategy = next(
            (
                str(entry.get("strategy_text", entry.get("strategy", "")))
                for entry in record.get("agent_strategies", [])
                if normalize_agent_id(entry.get("agent_id")) == aid
            ),
            "",
        )
        if not config.peer_visibility.haiku:
            for item in records:
                for candidate in item.get("candidates", []):
                    if candidate.get("haiku"):
                        strategy = strategy.replace(candidate["haiku"], "[句本文非公開]")
        summary = (
            f"採用{agent_round_points(record, aid)}句、累積採用率{cumulative_selection_rate(prefix, aid):.1%}"
            if selection_mode
            else f"{agent_round_points(record, aid, config.scoring.points)}点、累積平均{cumulative_mean(prefix, aid, config.scoring.points):.2f}、累積順位{ranks[aid]}位"
        )
        lines.append(
            f"- ラウンド{record['round']}（兼題: {record.get('theme', '')}）: "
            f"{summary}\n"
            f"  使用方針: {strategy}"
        )
        if config.peer_visibility.haiku:
            own = [
                candidate
                for candidate in record.get("candidates", [])
                if normalize_agent_id(candidate.get("agent_id")) == aid
            ]
            lines.extend(
                f"  - {candidate.get('haiku', '')}（{'採る' if candidate_selected(candidate) else '採らない'}）"
                if selection_mode
                else f"  - {candidate.get('haiku', '')}（{candidate.get('rank') or '選外'}、{candidate.get('haiku_points', 0)}点）"
                for candidate in own
            )
    return "\n".join(lines)
