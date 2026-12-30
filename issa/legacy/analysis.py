from __future__ import annotations

import itertools
import json
import math
import re
from pathlib import Path
from statistics import mean, stdev
from typing import Any

import matplotlib.pyplot as plt
from scipy import stats

from issa.domain.scoring import (
    agent_round_points,
    agent_round_selected_count,
    cumulative_ranks,
    cumulative_selection_rate,
    population_stddev,
    score_slope,
)
from issa.domain.strategy_config import StrategyConfig

APP_DIR = Path(__file__).resolve().parents[2]
DEFAULT_REFERENCE_RUN = APP_DIR / "data" / "20260818-194329"


def character_jaccard(first: str, second: str) -> float:
    left = set(re.sub(r"\s+", "", first))
    right = set(re.sub(r"\s+", "", second))
    union = left | right
    return len(left & right) / len(union) if union else 1.0


def round_similarity(candidates: list[dict[str, Any]], threshold: float = 0.6) -> dict[str, Any]:
    pairs = list(itertools.combinations(candidates, 2))
    similarities = [character_jaccard(a["haiku"], b["haiku"]) for a, b in pairs]
    near = [
        {
            "candidate_id_1": a["candidate_id"],
            "candidate_id_2": b["candidate_id"],
            "similarity": round(sim, 6),
        }
        for (a, b), sim in zip(pairs, similarities)
        if a["agent_id"] != b["agent_id"] and sim >= threshold
    ]
    return {
        "pair_count": len(pairs),
        "mean_character_jaccard": sum(similarities) / len(similarities) if similarities else 0.0,
        "near_duplicate_pair_count": len(near),
        "near_duplicate_pairs": near,
    }


def _one_sample_t_test(values: list[float], null_mean: float, alternative: str) -> dict[str, Any]:
    sample_mean = mean(values) if values else None
    if len(values) < 2:
        return {
            "n": len(values),
            "mean": sample_mean,
            "null_mean": null_mean,
            "t_statistic": None,
            "p_value": None,
            "confidence_interval_95": [None, None],
            "alternative": alternative,
        }
    sample_sd = stdev(values)
    standard_error = sample_sd / math.sqrt(len(values))
    if standard_error == 0:
        t_statistic = (
            -math.inf if sample_mean < null_mean else math.inf if sample_mean > null_mean else 0.0
        )
        p_value = (
            0.0
            if (alternative == "less" and sample_mean < null_mean)
            or (alternative == "greater" and sample_mean > null_mean)
            else 1.0
        )
        interval = [sample_mean, sample_mean]
    else:
        t_statistic = (sample_mean - null_mean) / standard_error
        p_value = (
            float(stats.t.cdf(t_statistic, len(values) - 1))
            if alternative == "less"
            else float(stats.t.sf(t_statistic, len(values) - 1))
        )
        critical = float(stats.t.ppf(0.975, len(values) - 1))
        interval = [
            sample_mean - critical * standard_error,
            sample_mean + critical * standard_error,
        ]
    return {
        "n": len(values),
        "mean": sample_mean,
        "sample_standard_deviation": sample_sd,
        "null_mean": null_mean,
        "t_statistic": t_statistic,
        "p_value": p_value,
        "confidence_interval_95": interval,
        "alternative": alternative,
    }


def _lag1_autocorrelation(values: list[float]) -> float | None:
    if len(values) < 3:
        return None
    left, right = values[:-1], values[1:]
    if len(set(left)) == 1 or len(set(right)) == 1:
        return None
    return float(stats.pearsonr(left, right).statistic)


def _load_reference_records(reference_run_dir: str | Path | None) -> list[dict[str, Any]]:
    if reference_run_dir is None:
        return []
    directory = Path(reference_run_dir)
    return [
        json.loads(path.read_text(encoding="utf-8"))
        for path in sorted(directory.glob("round_*.json"))
    ]


def _preregistered_analysis(
    records: list[dict[str, Any]],
    config: StrategyConfig,
    score_series: dict[str, list[int]],
    rank_series: dict[str, list[int]],
    reference_run_dir: str | Path | None,
) -> dict[str, Any]:
    frozen = list(config.agent_types.frozen)
    updating = [aid for aid in score_series if aid not in frozen]
    frozen_round_means = [
        mean(score_series[aid][index] for aid in frozen) for index in range(len(records))
    ]
    updating_round_means = [
        mean(score_series[aid][index] for aid in updating) for index in range(len(records))
    ]
    midpoint = len(records) // 2
    frozen_rank_means = [
        mean(rank_series[aid][index] for aid in frozen) for index in range(len(records))
    ]

    frozen_ids_pattern = "|".join(re.escape(aid) for aid in frozen)
    mention_pattern = re.compile(
        rf"{frozen_ids_pattern}|方針.{{0,12}}(?:変えない|変わらない|固定)|戦略.{{0,12}}(?:更新しない|固定)"
    )
    frozen_mentions = []
    for record in records:
        for entry in record.get("next_agent_strategies", []):
            if entry.get("agent_id") in updating:
                text = str(entry.get("strategy_text", ""))
                if mention_pattern.search(text):
                    frozen_mentions.append(
                        {
                            "round": record.get("round"),
                            "agent_id": entry.get("agent_id"),
                            "strategy_text": text,
                        }
                    )

    reference_records = _load_reference_records(reference_run_dir)
    prior_comparison: dict[str, Any] = {
        "reference_run_dir": str(Path(reference_run_dir).resolve()) if reference_run_dir else None,
        "available": bool(reference_records),
    }
    if reference_records:
        reference_records = reference_records[:10]
        reference_ids = sorted(
            {str(item.get("agent_id")) for item in reference_records[0].get("agent_strategies", [])}
        )
        prior_means = [
            mean(
                agent_round_points(record, aid, config.scoring.points)
                for record in reference_records
            )
            for aid in reference_ids
        ]
        current_first_ten = records[:10]
        current_means = [
            mean(
                agent_round_points(record, aid, config.scoring.points)
                for record in current_first_ten
            )
            for aid in updating
        ]
        prior_comparison.update(
            {
                "rounds_compared": min(10, len(records), len(reference_records)),
                "themes_match": [record.get("theme") for record in current_first_ten]
                == [record.get("theme") for record in reference_records],
                "previous_all_updating_agent_mean_sd": stdev(prior_means)
                if len(prior_means) > 1
                else 0.0,
                "current_updating_agent_mean_sd": stdev(current_means)
                if len(current_means) > 1
                else 0.0,
            }
        )

    primary_test = _one_sample_t_test(frozen_round_means, 5.5, "less")
    return {
        "primary_hypothesis": {
            "description": "Frozen-agent round mean is below the equal-allocation expectation of 5.5.",
            **primary_test,
            "alpha": 0.05,
            "significant": primary_test["p_value"] < 0.05
            if primary_test["p_value"] is not None
            else None,
            "round_values": frozen_round_means,
        },
        "secondary": {
            "updating_agent_round_mean_test": {
                **_one_sample_t_test(updating_round_means, 5.5, "greater"),
                "round_values": updating_round_means,
            },
            "frozen_time_halves": {
                "first_half_rounds": midpoint,
                "second_half_rounds": len(records) - midpoint,
                "first_half_mean": mean(frozen_round_means[:midpoint]) if midpoint else None,
                "second_half_mean": mean(frozen_round_means[midpoint:])
                if frozen_round_means[midpoint:]
                else None,
                "second_minus_first": mean(frozen_round_means[midpoint:])
                - mean(frozen_round_means[:midpoint])
                if midpoint and frozen_round_means[midpoint:]
                else None,
            },
            "frozen_cumulative_rank": {
                "round_values": frozen_rank_means,
                "monotonic_non_decreasing": all(
                    a <= b for a, b in zip(frozen_rank_means, frozen_rank_means[1:])
                ),
            },
        },
        "previous_run_comparison": prior_comparison,
        "observations": {
            "frozen_strategy_mentions": frozen_mentions,
            "lag1_score_autocorrelation": {
                "by_agent": {
                    aid: _lag1_autocorrelation(values) for aid, values in score_series.items()
                },
                "updating_group_mean": mean(
                    value
                    for aid in updating
                    if (value := _lag1_autocorrelation(score_series[aid])) is not None
                )
                if any(_lag1_autocorrelation(score_series[aid]) is not None for aid in updating)
                else None,
                "frozen_group_mean": mean(
                    value
                    for aid in frozen
                    if (value := _lag1_autocorrelation(score_series[aid])) is not None
                )
                if any(_lag1_autocorrelation(score_series[aid]) is not None for aid in frozen)
                else None,
            },
        },
    }


def analyze_run(
    records: list[dict[str, Any]],
    config: StrategyConfig,
    reference_run_dir: str | Path | None = DEFAULT_REFERENCE_RUN,
) -> dict[str, Any]:
    agent_ids = [f"A{i:02d}" for i in range(1, config.agents + 1)]
    if config.scoring.mode == "selection":
        return {
            "evaluation_mode": "selection",
            "agents": {
                aid: {
                    "selected_counts": (
                        counts := [agent_round_selected_count(record, aid) for record in records]
                    ),
                    "cumulative_selection_rates": [
                        cumulative_selection_rate(records[:end], aid)
                        for end in range(1, len(records) + 1)
                    ],
                    "selection_rate": cumulative_selection_rate(records, aid),
                    "slope": score_slope(counts),
                    "standard_deviation": population_stddev(counts),
                }
                for aid in agent_ids
            },
            "groups": {
                group: {
                    "agent_ids": (
                        ids := [
                            aid
                            for aid in agent_ids
                            if (aid in config.agent_types.frozen) == (group == "frozen")
                        ]
                    ),
                    "mean_selection_rate": mean(
                        cumulative_selection_rate(records, aid) for aid in ids
                    )
                    if ids
                    else None,
                }
                for group in ("updating", "frozen")
            },
            "round_similarity": [
                {"round": record["round"], **round_similarity(record["candidates"])}
                for record in records
            ],
            "analysis_note": "採用句数は固定しないため、順位配点方式の期待値5.5を用いた事前登録検定と旧ランとの得点比較は適用しない。",
        }
    score_series = {
        aid: [agent_round_points(record, aid, config.scoring.points) for record in records]
        for aid in agent_ids
    }
    rank_series = {aid: [] for aid in agent_ids}
    for end in range(1, len(records) + 1):
        ranks = cumulative_ranks(records[:end], agent_ids, config.scoring)
        for aid in agent_ids:
            rank_series[aid].append(ranks[aid])
    return {
        "agents": {
            aid: {
                "round_points": values,
                "slope": score_slope(values),
                "standard_deviation": population_stddev(values),
                "cumulative_rank": rank_series[aid],
            }
            for aid, values in score_series.items()
        },
        "round_similarity": [
            {"round": record["round"], **round_similarity(record["candidates"])}
            for record in records
        ],
        "preregistered_analysis": _preregistered_analysis(
            records, config, score_series, rank_series, reference_run_dir
        ),
    }


def save_analysis(
    session_dir: str | Path,
    records: list[dict[str, Any]],
    config: StrategyConfig,
    reference_run_dir: str | Path | None = DEFAULT_REFERENCE_RUN,
) -> dict[str, Any]:
    directory = Path(session_dir)
    report = analyze_run(records, config, reference_run_dir)
    (directory / "analysis.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    if not records:
        return report
    rounds = list(range(1, len(records) + 1))
    fig, axes = plt.subplots(2, 1, figsize=(11, 9), sharex=True)
    selection_mode = config.scoring.mode == "selection"
    for aid, values in report["agents"].items():
        axes[0].plot(
            rounds,
            values["selected_counts" if selection_mode else "round_points"],
            marker="o",
            label=aid,
        )
        axes[1].plot(
            rounds,
            values["cumulative_selection_rates" if selection_mode else "cumulative_rank"],
            marker="o",
            label=aid,
        )
    axes[0].set_ylabel("Selected haiku" if selection_mode else "Round points")
    axes[0].grid(alpha=0.3)
    axes[1].set_ylabel("Cumulative selection rate" if selection_mode else "Cumulative rank")
    axes[1].set_xlabel("Round")
    if selection_mode:
        axes[1].set_ylim(0, 1)
    else:
        axes[1].invert_yaxis()
    axes[1].grid(alpha=0.3)
    axes[0].legend(ncol=5, fontsize=8)
    fig.tight_layout()
    fig.savefig(directory / "progress.png", dpi=150)
    plt.close(fig)
    return report
