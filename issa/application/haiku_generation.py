from __future__ import annotations

import json
import re
from typing import Any

from issa.application.ports import TextGenerator
from issa.application.prompt_builders import (
    build_haiku_prompt,
    build_haiku_system_prompt,
)

HAIKU_GENERATION_TEMPERATURE = 0.8
HAIKU_GENERATION_MAX_ATTEMPTS = 3
HAIKU_GENERATION_MAX_OUTPUT_TOKENS = 3000


def _valid_haiku(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    line = value.strip().strip("「」")
    return line if 4 <= len(line) <= 30 else None


def _parse_json_haiku(text: str) -> list[str]:
    decoder = json.JSONDecoder()
    for match in re.finditer(r"[\[{]", text):
        try:
            value, _ = decoder.raw_decode(text[match.start() :])
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            value = value.get("haiku", value.get("haikus"))
        if not isinstance(value, list):
            continue
        parsed = [line for item in value if (line := _valid_haiku(item))]
        if parsed:
            return parsed
    return []


def parse_haiku(text: str, *, allow_duplicates: bool = False) -> list[str]:
    json_lines = _parse_json_haiku(text)
    if json_lines:
        return (json_lines if allow_duplicates else list(dict.fromkeys(json_lines)))[:10]

    lines: list[str] = []
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        line = re.sub(r"^(?:[-*・]\s*|\d+\s*[.、:)：]\s*)", "", line)
        line = line.strip().strip("「」")
        if parsed := _valid_haiku(line):
            lines.append(parsed)

    if allow_duplicates:
        return lines[:10]
    unique_lines: list[str] = []
    for line in lines:
        if line not in unique_lines:
            unique_lines.append(line)
    return unique_lines[:10]


def generate_haiku(
    client: TextGenerator,
    strategy: str | None = None,
    count: int = 10,
    agent_id: int | None = None,
    operation: str = "generate_haiku",
    theme: str | None = None,
    allow_duplicates: bool = False,
) -> list[str]:
    base_prompt = build_haiku_prompt(strategy, count=count, agent_id=agent_id, theme=theme)
    output_text = ""
    parsed: list[str] = []
    for attempt in range(HAIKU_GENERATION_MAX_ATTEMPTS):
        prompt = base_prompt
        if attempt:
            prompt += (
                f"\n\n前回の出力を解析できませんでした。必ず異なる俳句を{count}句、"
                "一行に一句ずつ、説明や見出しを付けずに出力してください。"
            )
        output_text = client.generate_text(
            prompt,
            instructions=build_haiku_system_prompt(),
            operation=operation,
            temperature=HAIKU_GENERATION_TEMPERATURE,
            max_output_tokens=HAIKU_GENERATION_MAX_OUTPUT_TOKENS,
        )
        parsed = parse_haiku(output_text, allow_duplicates=allow_duplicates)[:count]
        if len(parsed) == count:
            return parsed

    preview = output_text.replace("\r", " ").replace("\n", " ")[:300]
    call_info = client.get_last_call_info()
    usage = call_info.get("usage", {})
    raise ValueError(
        f"Expected {count} haiku, got {len(parsed)} after "
        f"{HAIKU_GENERATION_MAX_ATTEMPTS} attempts. "
        f"Last response preview={preview!r}; usage={usage}."
    )
