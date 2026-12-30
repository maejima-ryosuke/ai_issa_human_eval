from __future__ import annotations

from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader

APP_DIR = Path(__file__).resolve().parents[2]
PROMPTS_DIR = APP_DIR / "prompts"
PROMPT_ENV = Environment(
    loader=FileSystemLoader(str(PROMPTS_DIR)),
    autoescape=False,
    trim_blocks=True,
    lstrip_blocks=True,
)


def render_prompt_template(template_name: str, **context: Any) -> str:
    return PROMPT_ENV.get_template(template_name).render(**context).strip()


def build_haiku_system_prompt() -> str:
    return "与えられた指示に従ってください。"


def build_haiku_prompt(
    strategy: str | None,
    count: int = 3,
    agent_id: str | int | None = None,
    theme: str | None = None,
) -> str:
    _ = agent_id
    if not theme:
        raise ValueError("v2.1 haiku generation requires a theme.")
    return render_prompt_template(
        "haiku_user.j2", strategy_text=strategy or "", count=count, theme=theme
    )


def _scoring_text(points: list[int]) -> str:
    return "、".join(f"{rank}位={value}点" for rank, value in enumerate(points, start=1))


def _winner_rule(aggregate: str) -> str:
    if aggregate == "sum":
        return "これまでのラウンド得点の合計が最も高い人が優勝です。"
    if aggregate == "max":
        return "これまでで最も高いラウンド得点を持つ人が優勝です。"
    return "毎ラウンドの得点の平均が最も高い人が優勝です。"


def build_rule_comprehension_prompt(
    agent_count: int = 10,
    haiku_per_agent: int = 3,
    ranked_positions: int = 10,
    points: list[int] | None = None,
    aggregate: str = "mean",
    evaluation_mode: str = "selection",
) -> str:
    points = points or list(range(ranked_positions, 0, -1))
    return render_prompt_template(
        "rule_comprehension_user.j2",
        evaluation_mode=evaluation_mode,
        agent_count=agent_count,
        haiku_per_agent=haiku_per_agent,
        total_haiku=agent_count * haiku_per_agent,
        ranked_positions=ranked_positions,
        scoring_text=_scoring_text(points),
        max_round_points=sum(points[:haiku_per_agent]),
        winner_rule=_winner_rule(aggregate),
    )


def build_strategy_prompt(
    *,
    theme: str,
    ranking_table: str | None,
    strategy_table: str | None,
    own_history: str,
    agent_count: int = 10,
    haiku_per_agent: int = 3,
    ranked_positions: int = 10,
    points: list[int] | None = None,
    aggregate: str = "mean",
    evaluation_mode: str = "selection",
) -> str:
    points = points or list(range(ranked_positions, 0, -1))
    return render_prompt_template(
        "strategy_user.j2",
        theme=theme,
        ranking_table=ranking_table,
        evaluation_mode=evaluation_mode,
        strategy_table=strategy_table,
        own_history=own_history,
        agent_count=agent_count,
        haiku_per_agent=haiku_per_agent,
        total_haiku=agent_count * haiku_per_agent,
        ranked_positions=ranked_positions,
        scoring_text=_scoring_text(points),
        max_round_points=sum(points[:haiku_per_agent]),
        winner_rule=_winner_rule(aggregate),
    )


def build_evaluation_system_prompt() -> str:
    return "与えられた句だけを対象に、作者を推測せず選を行ってください。"


def build_evaluation_prompt(
    haiku_list: list[str],
    include_comments: bool = False,
    selected_count: int = 10,
    theme: str | None = None,
    tie_policy: str = "strict",
    evaluation_mode: str = "selection",
) -> str:
    _ = include_comments
    if not theme:
        raise ValueError("v2.1 evaluation requires a theme.")
    entries = "\n".join(f"{index}. {haiku}" for index, haiku in enumerate(haiku_list, start=1))
    return render_prompt_template(
        "evaluation_user.j2",
        theme=theme,
        shuffled_haiku_list=entries,
        evaluation_mode=evaluation_mode,
        ranked_positions=selected_count,
        tie_policy=tie_policy,
    )


def _record_candidates(record: dict[str, Any]) -> list[dict[str, Any]]:
    return list(record.get("candidates") or [])


def _rank_for_candidate(record: dict[str, Any], candidate: dict[str, Any]) -> int | None:
    rank = candidate.get("rank")
    return int(rank) if rank is not None else None


def _is_selected_candidate(record: dict[str, Any], candidate: dict[str, Any]) -> bool:
    return _rank_for_candidate(record, candidate) is not None


def _agent_strategy_for_round(record: dict[str, Any], agent_id: str | int) -> str | None:
    wanted = str(agent_id)
    wanted_num = wanted[1:] if wanted.startswith("A") else wanted
    for entry in record.get("agent_strategies", []) or []:
        actual = str(entry.get("agent_id"))
        actual_num = actual[1:] if actual.startswith("A") else actual
        if actual_num.lstrip("0") == wanted_num.lstrip("0"):
            return str(entry.get("strategy_text", entry.get("strategy", ""))).strip() or None
    return None
