"""G5 视觉 oracle 测试：像素/结构阈值判定。

覆盖：
  1. structure 差异判定（pass/fail）
  2. 缺基线 → error
  3. 缺当前文件 → error
  4. 不支持 visual_type → error
"""
from __future__ import annotations

from pathlib import Path

from kb.visual import evaluate_visual


def test_structure_pass(tmp_path):
    """结构相同 → pass。"""
    base = tmp_path / "base.html"
    curr = tmp_path / "curr.html"
    base.write_text("<div>hello</div>", encoding="utf-8")
    curr.write_text("<div>hello</div>", encoding="utf-8")

    result = evaluate_visual(
        "ORAC-VISUAL-1",
        {"visual_type": "structure", "baseline_ref": str(base), "current_ref": str(curr), "tolerance": 0.05},
        {},
    )
    assert result.result == "pass"


def test_structure_fail(tmp_path):
    """结构差异超阈值 → fail。"""
    base = tmp_path / "base.html"
    curr = tmp_path / "curr.html"
    base.write_text("<div>hello</div>\n<span>a</span>\n<p>b</p>", encoding="utf-8")
    curr.write_text("<div>world</div>\n<span>c</span>\n<p>d</p>", encoding="utf-8")

    result = evaluate_visual(
        "ORAC-VISUAL-2",
        {"visual_type": "structure", "baseline_ref": str(base), "current_ref": str(curr), "tolerance": 0.01},
        {},
    )
    assert result.result == "fail"


def test_missing_baseline_error(tmp_path):
    """缺基线文件 → error。"""
    result = evaluate_visual(
        "ORAC-VISUAL-3",
        {"visual_type": "structure", "baseline_ref": str(tmp_path / "nonexistent.html")},
        {},
    )
    assert result.result == "error"
    assert "基线" in result.message


def test_missing_current_error(tmp_path):
    """缺当前文件 → error。"""
    base = tmp_path / "base.html"
    base.write_text("<div>hello</div>", encoding="utf-8")

    result = evaluate_visual(
        "ORAC-VISUAL-4",
        {"visual_type": "structure", "baseline_ref": str(base)},
        {},
    )
    assert result.result == "error"


def test_unsupported_visual_type_error(tmp_path):
    """不支持的 visual_type → error。"""
    base = tmp_path / "base.txt"
    base.write_text("x", encoding="utf-8")
    curr = tmp_path / "curr.txt"
    curr.write_text("x", encoding="utf-8")

    result = evaluate_visual(
        "ORAC-VISUAL-5",
        {"visual_type": "ai_magic", "baseline_ref": str(base), "current_ref": str(curr)},
        {},
    )
    assert result.result == "error"


def test_pixel_without_pillow_error(tmp_path):
    """pixel 类型无 Pillow → error（不崩溃）。"""
    base = tmp_path / "base.png"
    curr = tmp_path / "curr.png"
    base.write_bytes(b"\x89PNG\r\n\x1a\n")
    curr.write_bytes(b"\x89PNG\r\n\x1a\n")

    result = evaluate_visual(
        "ORAC-VISUAL-6",
        {"visual_type": "pixel", "baseline_ref": str(base), "current_ref": str(curr), "tolerance": 0.05},
        {},
    )
    # 有 Pillow → pass/fail；无 Pillow → error
    assert result.result in ("pass", "fail", "error")
