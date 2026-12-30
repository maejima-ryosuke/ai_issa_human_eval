from __future__ import annotations

from typing import Any

INITIAL_AGENT_STRATEGY = ""


def generate_initial_agent_strategies(
    agent_count: int, seed: str | None = None
) -> list[dict[str, Any]]:
    _ = seed  # Kept for compatibility; initial agents are intentionally homogeneous.
    strategies: list[dict[str, Any]] = []

    for agent_id in range(1, agent_count + 1):
        strategies.append(
            {
                "agent_id": agent_id,
                "strategy": INITIAL_AGENT_STRATEGY,
                "source": "homogeneous",
            }
        )

    return strategies


def generate_random_agent_strategies(
    agent_count: int, seed: str | None = None
) -> list[dict[str, Any]]:
    return generate_initial_agent_strategies(agent_count, seed)


def make_agent_strategy_entries(
    variants: list[str], agent_count: int, source: str
) -> list[dict[str, Any]]:
    entries: list[dict[str, Any]] = []
    for agent_id in range(1, agent_count + 1):
        strategy = (
            variants[agent_id - 1]
            if agent_id <= len(variants)
            else "他のエージェントと異なる具体的な情景戦略を使う。"
        )
        entry = {"agent_id": agent_id, "strategy": str(strategy), "source": source}
        entries.append(entry)
    return entries
