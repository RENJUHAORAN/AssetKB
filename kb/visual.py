"""G5 视觉 oracle：截图基线 + 像素阈值判定。

设计原则（STATUS.md 明确）：
  - 不用大模型判断"看起来对不对"——不可复现
  - 先做像素/结构阈值
  - Pillow 为可选依赖，没装则 error（不崩溃）

两类视觉判定：
  - pixel：截图与基线的像素差异比例
  - structure：DOM 结构快照字符串 diff
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

from kb.oracle import PASS, FAIL, ERROR
from kb.runner import OracleResult


def evaluate_visual(
    oracle_id: str,
    props: dict[str, Any],
    payload: Any,
    *,
    evidence: dict | None = None,
    trace: list[str] | None = None,
) -> OracleResult:
    """评估视觉 oracle。

    props:
      visual_type: pixel | structure
      baseline_ref: 基线文件路径
      tolerance: 差异比例阈值（0~1，默认 0.05）
      current_ref: 当前截图/DOM 路径（从 payload 或 props 读）
    """
    visual_type = props.get("visual_type", "pixel")
    baseline_ref = props.get("baseline_ref")
    tolerance = float(props.get("tolerance") or 0.05)
    current_ref = props.get("current_ref") or (payload.get("current_ref") if isinstance(payload, dict) else None)

    if not baseline_ref:
        return OracleResult(
            oracle_id=oracle_id, result=ERROR,
            message="visual oracle 未定义 baseline_ref",
            evidence=evidence, trace=trace or [],
        )

    baseline_path = Path(baseline_ref)
    if not baseline_path.is_file():
        return OracleResult(
            oracle_id=oracle_id, result=ERROR,
            message=f"基线文件不存在: {baseline_ref}",
            evidence=evidence, trace=trace or [],
        )

    if not current_ref:
        return OracleResult(
            oracle_id=oracle_id, result=ERROR,
            message="未提供当前截图/DOM 路径（current_ref）",
            evidence=evidence, trace=trace or [],
        )

    current_path = Path(current_ref)
    if not current_path.is_file():
        return OracleResult(
            oracle_id=oracle_id, result=ERROR,
            message=f"当前文件不存在: {current_ref}",
            evidence=evidence, trace=trace or [],
        )

    if visual_type == "pixel":
        return _eval_pixel(oracle_id, baseline_path, current_path, tolerance, evidence, trace)
    elif visual_type == "structure":
        return _eval_structure(oracle_id, baseline_path, current_path, tolerance, evidence, trace)
    else:
        return OracleResult(
            oracle_id=oracle_id, result=ERROR,
            message=f"不支持的 visual_type: {visual_type}",
            evidence=evidence, trace=trace or [],
        )


def _eval_pixel(
    oracle_id: str,
    baseline: Path,
    current: Path,
    tolerance: float,
    evidence: dict | None,
    trace: list[str] | None,
) -> OracleResult:
    """像素差异判定（需 Pillow）。"""
    try:
        from PIL import Image, ImageChops  # type: ignore
    except ImportError:
        return OracleResult(
            oracle_id=oracle_id, result=ERROR,
            message="未安装 Pillow（pip install Pillow），无法做像素对比",
            evidence=evidence, trace=trace or [],
        )

    try:
        img_base = Image.open(baseline).convert("RGB")
        img_curr = Image.open(current).convert("RGB")
    except Exception as exc:
        return OracleResult(
            oracle_id=oracle_id, result=ERROR,
            message=f"图片读取失败: {exc}",
            evidence=evidence, trace=trace or [],
        )

    if img_base.size != img_curr.size:
        return OracleResult(
            oracle_id=oracle_id, result=FAIL,
            message=f"尺寸不一致: 基线 {img_base.size} vs 当前 {img_curr.size}",
            expected=f"尺寸 {img_base.size}",
            actual=f"尺寸 {img_curr.size}",
            evidence=evidence, trace=trace or [],
        )

    diff = ImageChops.difference(img_base, img_curr)
    diff_pixels = sum(1 for pixel in diff.getdata() if pixel != (0, 0, 0))
    total = img_base.size[0] * img_base.size[1]
    ratio = diff_pixels / total if total > 0 else 1.0

    if ratio <= tolerance:
        return OracleResult(
            oracle_id=oracle_id, result=PASS,
            message=f"像素差异 {ratio:.4f} ≤ 阈值 {tolerance}",
            expected=f"差异 ≤ {tolerance}",
            actual=f"差异 = {ratio:.4f}",
            evidence=evidence, trace=trace or [],
        )
    else:
        return OracleResult(
            oracle_id=oracle_id, result=FAIL,
            message=f"像素差异 {ratio:.4f} > 阈值 {tolerance}",
            expected=f"差异 ≤ {tolerance}",
            actual=f"差异 = {ratio:.4f}",
            evidence=evidence, trace=trace or [],
        )


def _eval_structure(
    oracle_id: str,
    baseline: Path,
    current: Path,
    tolerance: float,
    evidence: dict | None,
    trace: list[str] | None,
) -> OracleResult:
    """DOM 结构差异判定（字符串 diff）。"""
    try:
        base_text = baseline.read_text(encoding="utf-8")
        curr_text = current.read_text(encoding="utf-8")
    except Exception as exc:
        return OracleResult(
            oracle_id=oracle_id, result=ERROR,
            message=f"文件读取失败: {exc}",
            evidence=evidence, trace=trace or [],
        )

    import difflib
    diff_lines = list(difflib.unified_diff(base_text.splitlines(), curr_text.splitlines(), lineterm=""))
    diff_count = len([l for l in diff_lines if l.startswith("+") or l.startswith("-")]) - 2  # 减 header
    total = max(len(base_text.splitlines()), 1)
    ratio = diff_count / (2 * total) if total > 0 else 1.0

    if ratio <= tolerance:
        return OracleResult(
            oracle_id=oracle_id, result=PASS,
            message=f"结构差异 {ratio:.4f} ≤ 阈值 {tolerance}",
            expected=f"差异 ≤ {tolerance}",
            actual=f"差异 = {ratio:.4f}",
            evidence=evidence, trace=trace or [],
        )
    else:
        return OracleResult(
            oracle_id=oracle_id, result=FAIL,
            message=f"结构差异 {ratio:.4f} > 阈值 {tolerance}",
            expected=f"差异 ≤ {tolerance}",
            actual=f"差异 = {ratio:.4f}",
            evidence=evidence, trace=trace or [],
        )
