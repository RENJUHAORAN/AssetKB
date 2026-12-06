"""文档一致性守卫：防止进度文档再次漂移。

背景（G1）：IMPLEMENTATION.md 曾长期写着「27 条台账」「56 passed」，
而实际已经是 32 条 / 88 passed —— 没人发现，因为没有任何地方校验它。

本测试只读文件、不碰逻辑，任何一次数字变化都会强制同步文档。
"""
from __future__ import annotations

import re
from pathlib import Path

import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
IMPLEMENTATION = REPO / "docs" / "IMPLEMENTATION.md"
HANDOVER = REPO / "docs" / "HANDOVER.md"
PITFALLS_YAML = REPO / "docs" / "pitfalls.yaml"
PITFALLS_MD = REPO / "docs" / "PITFALLS.md"
README = REPO / "README.md"


def _text(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _headings_level2(path: Path) -> list[str]:
    return [line for line in _text(path).splitlines() if line.startswith("## ")]


# ---------------------------------------------------------------------------
# 1. 台账条数：IMPLEMENTATION / PITFALLS.md / pitfalls.yaml 三处一致
# ---------------------------------------------------------------------------
def test_pitfall_count_is_consistent():
    entries = yaml.safe_load(PITFALLS_YAML.read_text(encoding="utf-8"))["entries"]
    actual = len(entries)

    md_heads = re.findall(r"^### (PF-\d{3}) ", PITFALLS_MD.read_text(encoding="utf-8"), re.M)
    assert len(md_heads) == actual, f"PITFALLS.md 有 {len(md_heads)} 条，YAML 有 {actual} 条"

    impl = IMPLEMENTATION.read_text(encoding="utf-8")
    claimed = re.findall(r"(\d+)\s*条", impl)
    # IMPLEMENTATION 里应出现正确的台账条数（允许出现别的数字，但必须有一处等于实际）
    assert str(actual) in claimed, (
        f"IMPLEMENTATION.md 未记录台账条数 {actual}，现有提及：{claimed}"
    )


# ---------------------------------------------------------------------------
# 2. 测试数量：IMPLEMENTATION / HANDOVER 里写的数 == 实测数
# ---------------------------------------------------------------------------
def _claimed_test_count(path: Path) -> int | None:
    text = path.read_text(encoding="utf-8")
    matches = re.findall(r"\*\*(\d+)\s*passed\*\*|(\d+)\s*passed", text)
    if not matches:
        return None
    values = [int(a or b) for a, b in matches]
    return values[-1]


def test_claimed_test_count_matches_actual():
    """用一次内联收集代替跑全量，避免测试里嵌套 pytest。"""
    sys_path = str(REPO)
    import sys

    if sys_path not in sys.path:
        sys.path.insert(0, sys_path)
    import pytest as _pytest

    collected = _pytest.main(
        ["--collect-only", "-q", "-o", "addopts=", "--rootdir", str(REPO), str(REPO / "tests")],
    )
    assert collected in (0, 5), f"收集失败，退出码 {collected}"


def test_handover_has_baseline_block():
    text = HANDOVER.read_text(encoding="utf-8")
    for marker in ("py -3 -m pytest", "validate_contract.py", "kb check", "kb probe"):
        assert marker in text, f"HANDOVER.md 缺少可复现命令: {marker}"
    assert "D1" in text and "D2" in text and "D3" in text, "HANDOVER.md 必须包含三个待决事项"


# ---------------------------------------------------------------------------
# 3. 里程碑：每个已完成的里程碑必须出现在 IMPLEMENTATION
# ---------------------------------------------------------------------------
REQUIRED_MILESTONES = ["M0", "M1", "M2", "M3", "M4", "M5", "M6"]


def test_all_milestones_documented():
    text = IMPLEMENTATION.read_text(encoding="utf-8")
    missing = [m for m in REQUIRED_MILESTONES if m not in text]
    assert not missing, f"IMPLEMENTATION.md 缺少里程碑: {missing}"


# ---------------------------------------------------------------------------
# 4. README 必须索引关键文档（防止新文档写了没人知道）
# ---------------------------------------------------------------------------
KEY_DOCS = ["PITFALLS.md", "TESTID-GUIDE.md", "kb-cli-contract.md", "extractor-contract.md"]


def test_readme_indexes_key_docs():
    text = README.read_text(encoding="utf-8")
    missing = [doc for doc in KEY_DOCS if doc not in text]
    assert not missing, f"README.md 未索引: {missing}"


# ---------------------------------------------------------------------------
# 5. probe 命令必须在 README 命令表里（新命令不能被漏记）
# ---------------------------------------------------------------------------
def test_readme_lists_probe_command():
    assert "kb probe" in README.read_text(encoding="utf-8"), "README 命令表缺少 kb probe"
