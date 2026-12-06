"""报告信封：唯一对外的机器可读格式（schema/report.schema.json）。"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Iterable

from kb.model import SEVERITY_RANK, Violation

SCHEMA_VERSION = "1.0"

EXIT_CODES = {"pass": 0, "warn": 0, "fail": 1, "degraded": 4}


def now_iso() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def sort_items(items: Iterable[Violation]) -> list[Violation]:
    return sorted(items, key=lambda v: v.sort_key())


def build_envelope(
    *,
    command: str,
    items: list[Violation],
    checked: int,
    degraded: list[dict[str, str]] | None = None,
    root: str = ".",
    scope: dict[str, Any] | None = None,
    strict: bool = False,
    timestamp: bool = True,
    metrics: dict[str, Any] | None = None,
) -> dict[str, Any]:
    ordered_items = sort_items(items)
    errors = [i for i in ordered_items if i.severity == "error" and i.blocking]
    warnings = [i for i in ordered_items if i.severity == "warning"]
    degraded = degraded or []

    if errors or (strict and (warnings or degraded)):
        status = "fail"
    elif degraded:
        status = "degraded"
    elif warnings:
        status = "warn"
    else:
        status = "pass"

    by_code: dict[str, int] = {}
    for item in ordered_items:
        by_code[item.code] = by_code.get(item.code, 0) + 1

    envelope: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "command": command,
        "status": status,
    }
    if timestamp:
        envelope["generated_at"] = now_iso()
    envelope.update(
        {
            "root": root,
            "scope": scope or {},
            "summary": {
                "checked": checked,
                "errors": len(errors),
                "warnings": len(warnings),
                "by_code": dict(sorted(by_code.items())),
                "metrics": dict(sorted((metrics or {}).items())),
            },
            "items": [i.to_item() for i in ordered_items],
            "degraded_sources": sorted(degraded, key=lambda d: (d.get("source", ""), d.get("reason", ""))),
        }
    )
    return envelope


def exit_code_for(envelope: dict[str, Any]) -> int:
    return EXIT_CODES.get(str(envelope.get("status")), 1)


def render_md(envelope: dict[str, Any]) -> str:
    summary = envelope.get("summary", {})
    lines = [
        f"# kb {envelope.get('command')} — {envelope.get('status')}",
        "",
        f"- checked: {summary.get('checked', 0)}  errors: {summary.get('errors', 0)}  warnings: {summary.get('warnings', 0)}",
    ]
    if envelope.get("generated_at"):
        lines.append(f"- generated_at: {envelope['generated_at']}")
    metrics = summary.get("metrics") or {}
    if metrics:
        lines.append("- metrics: " + ", ".join(f"{k}={v}" for k, v in metrics.items()))
    degraded = envelope.get("degraded_sources") or []
    if degraded:
        lines += ["", "## 降级数据源", ""]
        lines += [f"- `{d.get('source')}`: {d.get('reason')}" for d in degraded]
    items = envelope.get("items") or []
    if items:
        lines += ["", "## 问题", "", "| 严重度 | 码 | 对象 | 说明 | 位置 |", "|---|---|---|---|---|"]
        for item in items:
            subject = item.get("subject") or {}
            loc = item.get("path") or ""
            if item.get("pointer"):
                loc = f"{loc}#{item['pointer']}" if loc else str(item["pointer"])
            lines.append(
                f"| {item.get('severity')} | {item.get('code')} | `{subject.get('id')}` | "
                f"{item.get('message')} | {loc} |"
            )
    return "\n".join(lines) + "\n"
