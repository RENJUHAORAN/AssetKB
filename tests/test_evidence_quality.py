"""台账/抽样证据可用性自检：evidence 必须能定位，且行内容与条目语义相符。

为什么需要这个测试（PF-028）：
  抽样表里的 file:line 是人工对账的唯一锚点。行号错了不会报错、不会崩溃，
  只会让人看到"证据指向一段无关代码"，然后怀疑整份样本 —— 这种错误必须机器拦。
"""
from __future__ import annotations

import csv
import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
RETEST_DIR = REPO / "reports" / "retest" / "AI_Pro_04"
SAMPLES = RETEST_DIR / "samples.csv"
SAMPLES_NEW = RETEST_DIR / "samples.new.csv"
META = RETEST_DIR / "samples.meta.json"
PITFALLS = REPO / "docs" / "pitfalls.yaml"

EVIDENCE_RE = re.compile(r"^(external:)?(.+):(\d+)$")
# 宽松的"外部仓"根目录：仅用于让 external: 证据也可校验（本机存在时才校验）
EXTERNAL_ROOTS = [Path("F:/AI_Pro_04"), Path("E:/booknest-demo")]


def _resolve(path_text: str) -> Path | None:
    """按仓库内 → 外部仓的顺序解析证据路径。

    注意候选顺序：抽样表里的路径是相对**被测仓**（AI_Pro_04）的，
    不能先查本仓库（会误命中同名文件，导致"文件存在但行号越界"的假象）。
    """
    path = Path(path_text)
    if path.is_absolute():
        return path if path.exists() else None
    for root in EXTERNAL_ROOTS:
        candidate = root / path
        if candidate.is_file():
            return candidate
    candidate = REPO / path
    if candidate.exists():
        return candidate
    return None


def _line_of(path: Path, line: int) -> str | None:
    try:
        lines = path.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        return None
    if line < 1 or line > len(lines):
        return None
    return lines[line - 1]


# ---------------------------------------------------------------------------
# 抽样表
# ---------------------------------------------------------------------------
def active_samples_path() -> Path:
    """返回**当前有效**的抽样文件。

    规则：samples.new.csv 存在时优先于已锁定的 samples.csv。
    原因：samples.csv 被 Excel 打开时无法重写，重生成会落到 samples.new.csv；
    若仍以“修改时间”判定，旧文件时间戳可能更新（Excel 自动保存），会校验到过期内容。
    """
    if SAMPLES_NEW.is_file():
        return SAMPLES_NEW
    if SAMPLES.is_file():
        return SAMPLES
    pytest.skip("尚未生成 samples.csv")


def _samples() -> list[dict]:
    return list(csv.DictReader(active_samples_path().open(encoding="utf-8-sig")))


def test_sample_evidence_format():
    problems = []
    for row in _samples():
        evidence = row["evidence"].split(" (")[0].strip()
        if not EVIDENCE_RE.match(evidence):
            problems.append(f"{row['sample_id']}: 非 file:line 格式 -> {evidence!r}")
    assert not problems, problems


def test_sample_evidence_resolvable():
    problems = []
    for row in _samples():
        evidence = row["evidence"].split(" (")[0].strip()
        match = EVIDENCE_RE.match(evidence)
        if not match:
            continue
        path = _resolve(match.group(2))
        if path is None:
            problems.append(f"{row['sample_id']}: 文件不存在 {match.group(2)}")
            continue
        if not path.is_file():
            problems.append(f"{row['sample_id']}: 不是文件 {match.group(2)}")
            continue
        line = int(match.group(3))
        total = len(path.read_text(encoding="utf-8", errors="ignore").splitlines())
        if line < 1 or line > total:
            problems.append(f"{row['sample_id']}: 行号越界 {evidence}（共 {total} 行）")
    assert not problems, problems


def test_sample_evidence_line_is_relevant():
    """行内容必须与样本种类对得上，防止 22 vs 26 这类偏移。"""
    dto_name = re.compile(r"^DTO-(?P<dto>[^-]+)-(?P<field>.+)$")
    problems = []
    for row in _samples():
        evidence = row["evidence"].split(" (")[0].strip()
        match = EVIDENCE_RE.match(evidence)
        if not match:
            continue
        path = _resolve(match.group(2))
        if path is None or not path.is_file():
            continue
        text = _line_of(path, int(match.group(3)))
        if text is None:
            continue
        kind = row["kind"]
        sample_id = row["sample_id"]
        if kind == "dto_field":
            parsed = dto_name.match(sample_id)
            field = parsed.group("field") if parsed else sample_id
            if field not in text:
                problems.append(f"{sample_id}: 该行不含字段名 {field!r} -> {text.strip()[:60]!r}")
        elif kind == "ui_call":
            if "http." not in text and "axios" not in text:
                problems.append(f"{sample_id}: 该行不是调用 -> {text.strip()[:60]!r}")
        elif kind == "ui_route":
            if "path:" not in text:
                problems.append(f"{sample_id}: 该行不是路由 -> {text.strip()[:60]!r}")
        elif kind == "api_route":
            if "@" not in text and "Mapping" not in text and "###" not in text:
                problems.append(f"{sample_id}: 该行不是接口声明 -> {text.strip()[:60]!r}")
    assert not problems, problems


def test_sample_ids_stable_and_unique():
    rows = _samples()
    ids = [row["sample_id"] for row in rows]
    assert len(rows) == 50, f"样本数应为 50，实际 {len(rows)}"
    assert len(ids) == len(set(ids)), "sample_id 重复"
    if META.is_file():
        meta = yaml.safe_load(META.read_text(encoding="utf-8"))
        assert sum(meta["counts"].values()) == len(rows), "meta.counts 与实际行数不一致"


# ---------------------------------------------------------------------------
# 台账
# ---------------------------------------------------------------------------
def test_pitfall_evidence_locatable():
    if not PITFALLS.is_file():
        pytest.skip("台账尚未生成")
    entries = yaml.safe_load(PITFALLS.read_text(encoding="utf-8"))["entries"]
    problems = []
    for entry in entries:
        for ref in entry["evidence"]:
            match = EVIDENCE_RE.match(ref)
            if not match:
                problems.append(f"{entry['id']}: 非 file:line -> {ref!r}")
                continue
            path = _resolve(match.group(2))
            if path is None:
                if match.group(1):
                    continue  # 外部仓离线，跳过
                problems.append(f"{entry['id']}: 文件不存在 {ref}")
                continue
            if not path.is_file():
                problems.append(f"{entry['id']}: 不是文件 {ref}")
                continue
            total = len(path.read_text(encoding="utf-8", errors="ignore").splitlines())
            if not (1 <= int(match.group(3)) <= total):
                problems.append(f"{entry['id']}: 行号越界 {ref}（共 {total} 行）")
            elif not match.group(3).isdigit():
                problems.append(f"{entry['id']}: 行号非数字 {ref}")
    assert not problems, problems
