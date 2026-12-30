from __future__ import annotations

import warnings
from dataclasses import asdict, dataclass, field

DEFAULT_POINTS = [10, 9, 8, 7, 6, 5, 4, 3, 2, 1]


@dataclass
class ScoringConfig:
    ranked_positions: int = 10
    points: list[int] = field(default_factory=lambda: list(DEFAULT_POINTS))
    aggregate: str = "mean"
    tie_policy: str = "strict"
    mode: str = "selection"

    def validate(self) -> None:
        if self.mode not in {"selection", "ranking"}:
            raise ValueError("scoring.mode must be 'selection' or 'ranking'.")
        if self.mode == "selection":
            return
        if self.ranked_positions < 1 or len(self.points) != self.ranked_positions:
            raise ValueError("points length must equal ranked_positions.")
        if self.aggregate not in {"mean", "sum", "max"}:
            raise ValueError("aggregate must be 'mean', 'sum', or 'max'.")
        if self.tie_policy not in {"strict", "allow"}:
            raise ValueError("tie_policy must be 'strict' or 'allow'.")


@dataclass
class ThemeConfig:
    source: str = "saijiki"
    predetermined: bool = True
    seed: int = 42
    scope: str = "all_seasons"
    season_rotation: bool = True

    def validate(self) -> None:
        if self.scope not in {"all_seasons", "current_season"}:
            raise ValueError("theme.scope must be 'all_seasons' or 'current_season'.")


@dataclass
class PeerVisibilityConfig:
    ranking_table: bool = True
    strategy_table: bool = True
    haiku: bool = True


@dataclass
class EvaluatorConfig:
    type: str = "llm"
    temperature: float = 0.0
    shuffle_presentation: bool = True

    def validate(self) -> None:
        if self.type not in {"llm", "human"}:
            raise ValueError("evaluator.type must be 'llm' or 'human'.")


@dataclass
class AgentTypesConfig:
    frozen: list[str] = field(default_factory=lambda: ["A09", "A10"])

    def validate(self, agent_ids: list[str]) -> None:
        if not 1 <= len(self.frozen) <= 3:
            raise ValueError("agent_types.frozen must contain between 1 and 3 agents.")
        if len(set(self.frozen)) != len(self.frozen):
            raise ValueError("agent_types.frozen must not contain duplicate agent IDs.")
        unknown = sorted(set(self.frozen) - set(agent_ids))
        if unknown:
            raise ValueError(f"Unknown frozen agent IDs: {', '.join(unknown)}")


@dataclass
class StrategyConfig:
    """Complete v2.1 run configuration (historic name kept for imports)."""

    agents: int = 10
    haiku_per_agent: int = 3
    rounds: int = 30
    agent_types: AgentTypesConfig = field(default_factory=AgentTypesConfig)
    scoring: ScoringConfig = field(default_factory=ScoringConfig)
    theme: ThemeConfig = field(default_factory=ThemeConfig)
    peer_visibility: PeerVisibilityConfig = field(default_factory=PeerVisibilityConfig)
    evaluator: EvaluatorConfig = field(default_factory=EvaluatorConfig)
    reveal_total_rounds: bool = False
    own_history_rounds: int = 10

    def validate(self, available_theme_count: int | None = None) -> None:
        if min(self.agents, self.haiku_per_agent, self.rounds) < 1:
            raise ValueError("agents, haiku_per_agent, and rounds must be positive.")
        if self.own_history_rounds < 1:
            raise ValueError("own_history_rounds must be positive.")
        agent_ids = [f"A{i:02d}" for i in range(1, self.agents + 1)]
        self.agent_types.validate(agent_ids)
        if self.rounds < 20:
            warnings.warn(
                "rounds below 20 have insufficient power for the frozen-agent experiment.",
                RuntimeWarning,
                stacklevel=2,
            )
        self.scoring.validate()
        self.theme.validate()
        self.evaluator.validate()
        if (
            self.theme.predetermined
            and available_theme_count is not None
            and self.rounds > available_theme_count
        ):
            raise ValueError("Not enough unique themes for all rounds.")
        if (
            self.scoring.mode == "ranking"
            and self.scoring.ranked_positions > self.agents * self.haiku_per_agent
        ):
            raise ValueError("ranked_positions cannot exceed total submitted haiku.")

    def snapshot(self) -> dict:
        return asdict(self)

    @classmethod
    def from_snapshot(cls, value: dict) -> "StrategyConfig":
        data = dict(value)
        data["agent_types"] = AgentTypesConfig(**data.get("agent_types", {}))
        scoring = dict(data.get("scoring", {}))
        scoring.setdefault("mode", "ranking")  # Snapshots before selection mode used rank points.
        data["scoring"] = ScoringConfig(**scoring)
        data["theme"] = ThemeConfig(**data.get("theme", {}))
        data["peer_visibility"] = PeerVisibilityConfig(**data.get("peer_visibility", {}))
        data["evaluator"] = EvaluatorConfig(**data.get("evaluator", {}))
        return cls(**data)


DEFAULT_RANK_POINTS = {rank: points for rank, points in enumerate(DEFAULT_POINTS, start=1)}


AGENT_COUNT = 10
HAIKU_PER_AGENT = 4
POET_IDS = [f"A{i:02d}" for i in range(1, AGENT_COUNT + 1)]


def build_exp01_strategy_config() -> StrategyConfig:
    return StrategyConfig(
        agents=AGENT_COUNT,
        haiku_per_agent=HAIKU_PER_AGENT,
        rounds=3,
        scoring=ScoringConfig(mode="selection", ranked_positions=5),
        peer_visibility=PeerVisibilityConfig(ranking_table=True, strategy_table=True, haiku=True),
        own_history_rounds=10,
    )
