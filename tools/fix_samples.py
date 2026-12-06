"""S4-A：修复 samples.csv 结构，判定原样保留。

背景：Excel 打开并另存后，表头下方多了 4 行"判定说明"，占掉了多余的列位，
导致完整解析时 gold/note 错位。本脚本只做结构修复，不碰任何 verdict。
"""
from __future__ import annotations

import csv
import sys
from pathlib import Path

RETEST = Path("reports/retest/AI_Pro_04")
SRC = RETEST / "samples.csv"
BAK = RETEST / "samples.csv.bak"
LEGEND = RETEST / "samples.legend.md"

FIELDS = ["sample_id", "kind", "predicted", "gold", "evidence", "verdict", "correct_value", "note", "recheck"]
VERDICTS = {"TP", "FP", "PARTIAL", "FN", "UNKNOWN"}


def main() -> int:
    text = SRC.read_text(encoding="utf-8-sig")
    lines = text.splitlines()
    header_end = max(i for i, line in enumerate(lines[:3]) if line.startswith("sample_id")) + 1
    header = lines[header_end - 1]

    # 表头之后、第一条数据之前的连续非数据行 = 判定说明
    legend: list[str] = []
    body_start = header_end
    while body_start < len(lines) and lines[body_start] and not lines[body_start].split(",")[0].startswith(("API-", "ROUTE-", "DTO-", "STATE-", "GUARD-", "CALL-", "LOC-")):
        legend.append(lines[body_start])
        body_start += 1
    data_lines = [line for line in lines[body_start:] if line.strip()]

    rows = [next(csv.reader([line])) for line in data_lines]
    fixed: list[dict] = []
    problems: list[str] = []
    for raw in rows:
        if len(raw) < 9:
            problems.append(f"列数不足({len(raw)}): {raw[0] if raw else '<empty>'}")
            continue
        row = dict(zip(FIELDS, raw[:9]))
        if row["verdict"].strip() not in VERDICTS:
            problems.append(f"{row['sample_id']}: 非法 verdict={row['verdict']!r}")
        fixed.append(row)

    before = _distribution(rows)
    after = _distribution([[r[f] for f in FIELDS] for r in fixed])

    BAK.write_text(text, encoding="utf-8-sig")
    with SRC.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(fixed)

    legend_lines = ["# 判定说明（从 samples.csv 表头下方移出）", ""]
    legend_lines += [line.replace('"', "").strip() for line in legend if line.replace('"', "").strip()]
    LEGEND.write_text("\n".join(legend_lines) + "\n", encoding="utf-8")

    print(f"header columns: {len(next(csv.reader([header])))}")
    print(f"rows fixed: {len(fixed)} | problems: {len(problems)}")
    for problem in problems:
        print("  !", problem)
    print("verdict distribution before:", before)
    print("verdict distribution after :", after)
    assert before == after, "判定分布变化，拒绝写入"
    assert len(fixed) == 50
    return 0


def _distribution(rows: list[list[str]]) -> dict[str, int]:
    out: dict[str, int] = {}
    for raw in rows:
        if len(raw) < 6:
            continue
        key = raw[5].strip() or "(empty)"
        out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items()))


if __name__ == "__main__":
    sys.exit(main())
