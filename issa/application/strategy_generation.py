from __future__ import annotations

from issa.application.ports import TextGenerator
from issa.application.prompt_builders import (
    build_rule_comprehension_prompt,
    build_strategy_prompt,
)
from issa.application.strategy_context import (
    build_own_history,
    build_ranking_table,
    build_strategy_table,
)
from issa.domain.strategy_config import StrategyConfig

STRATEGY_UPDATE_TEMPERATURE = 0.2


def parse_strategy_update(text: str) -> str:
    value = text.strip()
    if not value:
        raise ValueError("Strategy response was empty.")
    return value


def build_strategy_update_prompt_for_agent(
    records: list[dict],
    agent_id,
    selected_count: int = 10,
    config: StrategyConfig | None = None,
    agent_count: int | None = None,
    pseudonym_map=None,
) -> str:
    _ = pseudonym_map
    config = config or StrategyConfig()
    if not records:
        raise ValueError("A completed round is required to update strategy.")
    return build_strategy_prompt(
        theme=str(records[-1]["theme"]),
        ranking_table=build_ranking_table(records[-1], config),
        strategy_table=build_strategy_table(records, config),
        own_history=build_own_history(records, agent_id, config=config),
        agent_count=agent_count or config.agents,
        haiku_per_agent=config.haiku_per_agent,
        ranked_positions=selected_count,
        points=config.scoring.points,
        aggregate=config.scoring.aggregate,
        evaluation_mode=config.scoring.mode,
    )


def generate_agent_strategy_update(
    client: TextGenerator,
    records: list[dict],
    agent_id,
    selected_count: int = 10,
    operation: str | None = None,
    config: StrategyConfig | None = None,
    agent_count: int | None = None,
    pseudonym_map=None,
) -> str:
    prompt = build_strategy_update_prompt_for_agent(
        records, agent_id, selected_count, config, agent_count, pseudonym_map
    )
    output = client.generate_text(
        prompt,
        operation=operation or f"generate_strategy_{agent_id}",
        max_output_tokens=5000,
        temperature=STRATEGY_UPDATE_TEMPERATURE,
    )
    return parse_strategy_update(output)


def generate_rule_comprehension(
    client: TextGenerator, config: StrategyConfig, agent_id: str
) -> str:
    prompt = build_rule_comprehension_prompt(
        config.agents,
        config.haiku_per_agent,
        config.scoring.ranked_positions,
        config.scoring.points,
        config.scoring.aggregate,
        config.scoring.mode,
    )
    return client.generate_text(
        prompt, operation=f"rule_comprehension_{agent_id}", max_output_tokens=600, temperature=0.2
    ).strip()
