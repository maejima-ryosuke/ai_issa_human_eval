from __future__ import annotations

import random
from datetime import date
from pathlib import Path

from issa.domain.strategy_config import ThemeConfig

KIGO_PATH = Path(__file__).resolve().parents[2] / "data" / "saijiki_kigo.txt"


def load_kigo(path: str | Path = KIGO_PATH) -> list[tuple[str, str]]:
    entries: list[tuple[str, str]] = []
    for raw in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        season, word = (part.strip() for part in line.split("\t", 1))
        entries.append((season, word))
    if len({word for _, word in entries}) != len(entries):
        raise ValueError("The kigo list contains duplicate words.")
    return entries


def current_season(today: date | None = None) -> str:
    month = (today or date.today()).month
    if month in {3, 4, 5}:
        return "春"
    if month in {6, 7, 8}:
        return "夏"
    if month in {9, 10, 11}:
        return "秋"
    return "冬"


def predetermine_themes(
    rounds: int, config: ThemeConfig, *, today: date | None = None
) -> list[str]:
    entries = load_kigo()
    if config.scope == "current_season":
        season = current_season(today)
        entries = [entry for entry in entries if entry[0] == season]
        words = [word for _, word in entries]
        if rounds > len(words):
            raise ValueError(
                f"Requested {rounds} unique themes, but only {len(words)} are available."
            )
        return random.Random(config.seed).sample(words, rounds)

    if not config.season_rotation:
        words = [word for _, word in entries]
        if rounds > len(words):
            raise ValueError(
                f"Requested {rounds} unique themes, but only {len(words)} are available."
            )
        return random.Random(config.seed).sample(words, rounds)

    # 新年の季語は冬の抽選プールに含め、春→夏→秋→冬の循環を崩さない。
    season_order = ["春", "夏", "秋", "冬"]
    rng = random.Random(config.seed)
    start = rng.randrange(len(season_order))
    rotation = season_order[start:] + season_order[:start]
    pools = {
        season: [
            word
            for entry_season, word in entries
            if ("冬" if entry_season == "新年" else entry_season) == season
        ]
        for season in season_order
    }
    for pool in pools.values():
        rng.shuffle(pool)
    selected: list[str] = []
    used = {season: 0 for season in season_order}
    for index in range(rounds):
        season = rotation[index % len(rotation)]
        if used[season] >= len(pools[season]):
            raise ValueError(f"Not enough unique {season} themes for the requested rotation.")
        selected.append(pools[season][used[season]])
        used[season] += 1
    return selected
