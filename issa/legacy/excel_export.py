from __future__ import annotations

import json
import os
from math import ceil
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.table import Table, TableStyleInfo

OUTPUT_FILENAME = "kukai_results.xlsx"
HEADER_FILL = PatternFill("solid", fgColor="1F4E78")
HEADER_FONT = Font(name="Meiryo", color="FFFFFF", bold=True)
TITLE_FILL = PatternFill("solid", fgColor="D9EAF7")
TITLE_FONT = Font(name="Meiryo", color="17365D", bold=True, size=16)
GOLD_FILL = PatternFill("solid", fgColor="FFF2CC")
SILVER_FILL = PatternFill("solid", fgColor="E7E6E6")
BRONZE_FILL = PatternFill("solid", fgColor="FCE4D6")


def _read_json(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}


def load_round_records(session_dir: str | Path) -> list[dict[str, Any]]:
    directory = Path(session_dir)
    return [_read_json(path) for path in sorted(directory.glob("round_*.json")) if path.is_file()]


def _strategy_text(entry: dict[str, Any]) -> str:
    return str(entry.get("strategy_text", entry.get("strategy", "")) or "")


def _strategy_map(record: dict[str, Any], key: str) -> dict[str, str]:
    return {
        str(entry.get("agent_id")): _strategy_text(entry)
        for entry in record.get(key, []) or []
        if isinstance(entry, dict) and entry.get("agent_id") is not None
    }


def _candidates(record: dict[str, Any]) -> list[dict[str, Any]]:
    return [item for item in record.get("candidates", []) or [] if isinstance(item, dict)]


def _agent_ids(record: dict[str, Any]) -> list[str]:
    ids = {
        str(entry.get("agent_id"))
        for entry in record.get("agent_strategies", []) or []
        if entry.get("agent_id") is not None
    }
    ids.update(
        str(item.get("agent_id"))
        for item in _candidates(record)
        if item.get("agent_id") is not None
    )
    return sorted(ids)


def _add_table(sheet, reference: str, name: str) -> None:
    table = Table(displayName=name, ref=reference)
    table.tableStyleInfo = TableStyleInfo(
        name="TableStyleMedium2",
        showFirstColumn=False,
        showLastColumn=False,
        showRowStripes=True,
        showColumnStripes=False,
    )
    sheet.add_table(table)


def _style_tabular_sheet(
    sheet,
    widths: dict[str, float],
    *,
    wrap_columns: set[str] | None = None,
    long_rows: bool = False,
) -> None:
    sheet.freeze_panes = "A2"
    sheet.sheet_view.showGridLines = False
    for cell in sheet[1]:
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center")
    sheet.row_dimensions[1].height = 26
    for column, width in widths.items():
        sheet.column_dimensions[column].width = width
    wrap_columns = wrap_columns or set()
    for row in range(2, sheet.max_row + 1):
        if long_rows:
            estimated_lines = 2
            for column in wrap_columns:
                text = str(sheet[f"{column}{row}"].value or "")
                chars_per_line = max(20, int(widths.get(column, 30) * 0.7))
                line_count = sum(
                    max(1, ceil(len(line) / chars_per_line)) for line in text.splitlines() or [""]
                )
                estimated_lines = max(estimated_lines, line_count)
            sheet.row_dimensions[row].height = min(409, max(30, estimated_lines * 15))
        for column in wrap_columns:
            sheet[f"{column}{row}"].alignment = Alignment(vertical="top", wrap_text=True)
        for cell in sheet[row]:
            if cell.column_letter not in wrap_columns:
                cell.alignment = Alignment(vertical="top")


def _apply_rank_colors(sheet, rank_column: str, start_row: int = 2) -> None:
    for row in range(start_row, sheet.max_row + 1):
        rank = sheet[f"{rank_column}{row}"].value
        fill = (
            GOLD_FILL
            if rank == 1
            else SILVER_FILL
            if rank == 2
            else BRONZE_FILL
            if rank == 3
            else None
        )
        if fill:
            sheet[f"{rank_column}{row}"].fill = fill


def export_kukai_results_excel(
    session_dir: str | Path,
    records: list[dict[str, Any]] | None = None,
    output_filename: str = OUTPUT_FILENAME,
) -> Path:
    directory = Path(session_dir)
    directory.mkdir(parents=True, exist_ok=True)
    records = list(records) if records is not None else load_round_records(directory)
    records.sort(key=lambda item: int(item.get("round", 0)))
    if not records:
        raise ValueError(f"No round records found in {directory}.")
    manifest = _read_json(directory / "run.json")
    selection_mode = records[0].get("evaluation_mode") == "selection"

    workbook = Workbook()
    overview = workbook.active
    overview.title = "概要"
    haiku_sheet = workbook.create_sheet("俳句一覧")
    strategy_sheet = workbook.create_sheet("戦略一覧")
    mapping_sheet = workbook.create_sheet("戦略と俳句")

    overview.sheet_view.showGridLines = False
    overview["A1"] = "AI句会 実行結果"
    overview["A1"].fill = TITLE_FILL
    overview["A1"].font = TITLE_FONT
    metadata = [
        ("実行ID", directory.name),
        ("バージョン", manifest.get("version", "")),
        ("完了ラウンド数", len(records)),
        ("エージェント数", len(_agent_ids(records[-1]))),
        (
            "1体あたり出句数",
            len(
                [
                    c
                    for c in _candidates(records[-1])
                    if str(c.get("agent_id")) == _agent_ids(records[-1])[0]
                ]
            )
            if _agent_ids(records[-1])
            else 0,
        ),
        ("兼題seed", manifest.get("theme_seed", "")),
        ("凍結エージェント", ", ".join(manifest.get("agent_types", {}).get("frozen", []))),
        ("種戦略", manifest.get("seed_strategy", "")),
        (
            "凍結戦略検証",
            manifest.get("frozen_strategy_verification", {}).get("all_equal_to_seed", ""),
        ),
        ("Excel生成元", str(directory.resolve())),
    ]
    overview.append(["項目", "値"])
    for row in metadata:
        overview.append(list(row))
    theme_start = len(metadata) + 4
    overview.cell(theme_start, 1, "ラウンド")
    overview.cell(theme_start, 2, "兼題")
    for offset, record in enumerate(records, start=1):
        overview.cell(theme_start + offset, 1, int(record.get("round", offset)))
        overview.cell(theme_start + offset, 2, str(record.get("theme", "")))
    for row in (2, theme_start):
        for cell in overview[row]:
            cell.fill = HEADER_FILL
            cell.font = HEADER_FONT
            cell.alignment = Alignment(horizontal="center")
    overview.column_dimensions["A"].width = 24
    overview.column_dimensions["B"].width = 80
    overview.freeze_panes = "A2"
    for row in range(3, 3 + len(metadata)):
        overview[f"B{row}"].alignment = Alignment(wrap_text=True, vertical="top")
    _add_table(overview, f"A2:B{2 + len(metadata)}", "RunMetadata")
    _add_table(overview, f"A{theme_start}:B{theme_start + len(records)}", "ThemeSchedule")

    haiku_headers = [
        "ラウンド",
        "兼題",
        "エージェントID",
        "句番号",
        "俳句",
        "提示番号",
        "順位",
        "句得点",
        "ラウンド得点",
        "累積平均",
        "累積順位",
        "候補ID",
        "エージェント種別",
        "戦略更新実行",
    ]
    if selection_mode:
        haiku_headers[6:11] = ["採否", "採用フラグ", "採用句数", "平均採用句数", "累積採用率"]
    haiku_sheet.append(haiku_headers)
    for record in records:
        for candidate in sorted(
            _candidates(record),
            key=lambda item: (str(item.get("agent_id", "")), int(item.get("haiku_index", 0))),
        ):
            haiku_sheet.append(
                [
                    record.get("round"),
                    record.get("theme", ""),
                    candidate.get("agent_id"),
                    candidate.get("haiku_index"),
                    candidate.get("haiku", ""),
                    candidate.get("presentation_no"),
                    ("採る" if candidate.get("selected") else "採らない")
                    if selection_mode
                    else candidate.get("rank"),
                    candidate.get("haiku_points", 0),
                    candidate.get("round_points", 0),
                    candidate.get("cumulative_mean", 0),
                    candidate.get("cumulative_selection_rate")
                    if selection_mode
                    else candidate.get("cumulative_rank"),
                    candidate.get("candidate_id", ""),
                    candidate.get("agent_type", ""),
                    candidate.get("strategy_updated", ""),
                ]
            )
    _style_tabular_sheet(
        haiku_sheet,
        {
            "A": 10,
            "B": 14,
            "C": 14,
            "D": 9,
            "E": 34,
            "F": 10,
            "G": 8,
            "H": 9,
            "I": 12,
            "J": 12,
            "K": 10,
            "L": 24,
            "M": 16,
            "N": 14,
        },
        wrap_columns={"E"},
    )
    for cell in haiku_sheet["J"][1:]:
        cell.number_format = "0.00"
    if selection_mode:
        for cell in haiku_sheet["K"][1:]:
            cell.number_format = "0.0%"
    else:
        _apply_rank_colors(haiku_sheet, "G")
    _add_table(haiku_sheet, f"A1:N{haiku_sheet.max_row}", "HaikuLog")

    strategy_headers = [
        "ラウンド",
        "兼題",
        "エージェントID",
        "このラウンドで使用した戦略",
        "このラウンド後に出力した次回戦略",
        "ラウンド得点",
        "累積平均",
        "累積順位",
        "エージェント種別",
        "戦略更新実行",
    ]
    if selection_mode:
        strategy_headers[5:8] = ["採用句数", "平均採用句数", "累積採用率"]
    strategy_sheet.append(strategy_headers)
    for record in records:
        used = _strategy_map(record, "agent_strategies")
        next_strategy = _strategy_map(record, "next_agent_strategies")
        results = {
            str(item.get("agent_id")): item for item in record.get("agent_results", []) or []
        }
        for agent_id in _agent_ids(record):
            result = results.get(agent_id, {})
            strategy_sheet.append(
                [
                    record.get("round"),
                    record.get("theme", ""),
                    agent_id,
                    used.get(agent_id, ""),
                    next_strategy.get(agent_id, ""),
                    result.get("round_points", 0),
                    result.get("cumulative_mean", 0),
                    result.get("cumulative_selection_rate")
                    if selection_mode
                    else result.get("cumulative_rank"),
                    result.get("agent_type", ""),
                    result.get("strategy_updated", ""),
                ]
            )
    _style_tabular_sheet(
        strategy_sheet,
        {
            "A": 10,
            "B": 14,
            "C": 14,
            "D": 120,
            "E": 120,
            "F": 12,
            "G": 12,
            "H": 10,
            "I": 16,
            "J": 14,
        },
        wrap_columns={"D", "E"},
        long_rows=True,
    )
    for cell in strategy_sheet["G"][1:]:
        cell.number_format = "0.00"
    if selection_mode:
        for cell in strategy_sheet["H"][1:]:
            cell.number_format = "0.0%"
    _add_table(strategy_sheet, f"A1:J{strategy_sheet.max_row}", "StrategyLog")

    max_haiku = max(
        len(
            [
                candidate
                for candidate in _candidates(record)
                if str(candidate.get("agent_id")) == agent_id
            ]
        )
        for record in records
        for agent_id in _agent_ids(record)
    )
    mapping_headers = ["ラウンド", "兼題", "エージェントID", "使用戦略"]
    for index in range(1, max_haiku + 1):
        mapping_headers.extend(
            [
                f"俳句{index}",
                f"採否{index}" if selection_mode else f"順位{index}",
                f"採用フラグ{index}" if selection_mode else f"得点{index}",
            ]
        )
    mapping_headers.extend(
        ["採用句数", "平均採用句数", "累積採用率", "エージェント種別", "戦略更新実行"]
        if selection_mode
        else ["ラウンド得点", "累積平均", "累積順位", "エージェント種別", "戦略更新実行"]
    )
    mapping_sheet.append(mapping_headers)
    for record in records:
        used = _strategy_map(record, "agent_strategies")
        results = {
            str(item.get("agent_id")): item for item in record.get("agent_results", []) or []
        }
        by_agent = {agent_id: [] for agent_id in _agent_ids(record)}
        for candidate in _candidates(record):
            by_agent.setdefault(str(candidate.get("agent_id")), []).append(candidate)
        for agent_id in sorted(by_agent):
            own = sorted(by_agent[agent_id], key=lambda item: int(item.get("haiku_index", 0)))
            slots: list[Any] = []
            for index in range(max_haiku):
                candidate = own[index] if index < len(own) else {}
                outcome = (
                    ("採る" if candidate["selected"] else "採らない")
                    if selection_mode and candidate
                    else candidate.get("rank")
                )
                slots.extend(
                    [candidate.get("haiku", ""), outcome, candidate.get("haiku_points", 0)]
                )
            result = results.get(agent_id, {})
            mapping_sheet.append(
                [
                    record.get("round"),
                    record.get("theme", ""),
                    agent_id,
                    used.get(agent_id, ""),
                    *slots,
                    result.get("round_points", 0),
                    result.get("cumulative_mean", 0),
                    result.get("cumulative_selection_rate")
                    if selection_mode
                    else result.get("cumulative_rank"),
                    result.get("agent_type", ""),
                    result.get("strategy_updated", ""),
                ]
            )
    mapping_widths = {"A": 10, "B": 14, "C": 14, "D": 120}
    mapping_wrap = {"D"}
    rank_columns: list[str] = []
    for index in range(max_haiku):
        haiku_col = get_column_letter(5 + index * 3)
        rank_col = get_column_letter(6 + index * 3)
        points_col = get_column_letter(7 + index * 3)
        mapping_widths.update({haiku_col: 30, rank_col: 8, points_col: 8})
        mapping_wrap.add(haiku_col)
        rank_columns.append(rank_col)
    round_points_col = get_column_letter(5 + max_haiku * 3)
    mean_col = get_column_letter(6 + max_haiku * 3)
    cumulative_rank_col = get_column_letter(7 + max_haiku * 3)
    agent_type_col = get_column_letter(8 + max_haiku * 3)
    strategy_updated_col = get_column_letter(9 + max_haiku * 3)
    mapping_widths.update(
        {
            round_points_col: 12,
            mean_col: 12,
            cumulative_rank_col: 10,
            agent_type_col: 16,
            strategy_updated_col: 14,
        }
    )
    _style_tabular_sheet(mapping_sheet, mapping_widths, wrap_columns=mapping_wrap, long_rows=True)
    for cell in mapping_sheet[mean_col][1:]:
        cell.number_format = "0.00"
    if selection_mode:
        for cell in mapping_sheet[cumulative_rank_col][1:]:
            cell.number_format = "0.0%"
    else:
        for rank_column in rank_columns:
            _apply_rank_colors(mapping_sheet, rank_column)
    last_column = get_column_letter(mapping_sheet.max_column)
    _add_table(mapping_sheet, f"A1:{last_column}{mapping_sheet.max_row}", "StrategyHaikuMap")

    output_path = directory / output_filename
    temporary_path = directory / f".{output_filename}.tmp.xlsx"
    workbook.save(temporary_path)
    # Re-open once before replacement to catch corrupt package output early.
    check = load_workbook(temporary_path, read_only=True, data_only=False)
    check.close()
    os.replace(temporary_path, output_path)
    return output_path
