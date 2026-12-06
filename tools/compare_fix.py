#!/usr/bin/env python3
"""S5 修复前后对比（不依赖判定，只看抽取能力）。

输出 after-fix/COMPARE.md：每个 kind 的抽取数量、与金标准的直接匹配数、
以及未被任何页面归属的调用/locator 统计。
"""
from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from kb.adapters.spring import SpringAdapter  # noqa: E402
from kb.adapters.vue import VueAdapter  # noqa: E402

RETEST = ROOT / "reports" / "retest" / "AI_Pro_04"
AFTER = RETEST / "after-fix"


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, OSError):
            pass
    repo = Path("F:/AI_Pro_04")
    spring = SpringAdapter().extract({"root": repo / "backend", "repo_root": repo, "commit": "x"})
    vue = VueAdapter().extract({"root": repo / "frontend", "repo_root": repo, "commit": "x"})
    gold = json.loads((AFTER / "gold" / "gold.json").read_text(encoding="utf-8"))

    routes = {(f["attrs"]["method"], f["attrs"]["path"]) for f in spring["facts"] if f["kind"] == "http_route"}
    gold_api = {(item["method"], item["path"]) for item in gold["api"]}

    calls = [f for f in vue["facts"] if f["kind"] == "ui_call"]
    call_pairs = {(f["attrs"]["method"], f["attrs"]["url"]) for f in calls}
    gold_calls = {(item["method"], item["url"]) for item in gold["frontend_calls"]}

    state = next((f for f in spring["facts"] if f["kind"] == "state_enum" and f["attrs"]["enum"] == "LoanStatus"), None)
    transitions = list(dict.fromkeys(
        (t["from"], t["to"]) for t in (state or {}).get("attrs", {}).get("transitions") or []
    ))

    unattributed_calls = sum(1 for f in calls if not f["attrs"].get("page_route"))
    locators = [f for f in vue["facts"] if f["kind"] == "ui_locator"]
    unattributed_locators = sum(1 for f in locators if not f["attrs"].get("page_route"))

    def notes(doc):
        return (doc.get("degraded") or {}).get("notes") or []

    crash_notes = [n for n in notes(spring) + notes(vue) if "Permission denied" in n]

    lines = ["# S5 修复前后对比（抽取能力，不依赖人工判定）", ""]
    lines.append("| 指标 | 基线 | 修复后 | 结论 |")
    lines.append("|---|---|---|---|")
    lines.append(f"| api 端点抽取数 | 10/16 | **{len(routes & gold_api)}/16** | {'✅' if len(routes & gold_api) == 16 else '❌'} |")
    lines.append(f"| api 端点错误数（契约外） | 6 | **{len(routes - gold_api)}** | {'✅' if not (routes - gold_api) else '❌'} |")
    lines.append(f"| 前端调用抽取数 | 0/16 | **{len(call_pairs & gold_calls)}/16** | {'✅' if len(call_pairs & gold_calls) >= 12 else '⚠️'} |")
    lines.append(f"| 状态迁移条数 | 0 | **{len(transitions)}** | {'✅' if transitions else '❌'} |")
    lines.append(f"| 崩溃式 degraded | 1（node_modules） | **{len(crash_notes)}** | {'✅' if not crash_notes else '❌'} |")
    lines.append(f"| 无页面归属的调用 | 0（全丢） | {unattributed_calls}/{len(calls)}（已记 degraded） | ✅ 可见 |")
    lines.append(f"| 无页面归属的定位器 | 2（静默） | {unattributed_locators}/{len(locators)}（已记 degraded） | ✅ 可见 |")
    lines.append("")

    lines.append("## 状态迁移明细（LoanStatus）")
    lines.append("")
    lines.append("| from | to | 说明 |")
    lines.append("|---|---|---|")
    for frm, to in transitions:
        note = "源状态由 getStatus() 守卫确定" if frm != "*" else "源状态未在方法内出现，规则记为 *"
        lines.append(f"| `{frm}` | `{to}` | {note} |")
    lines.append("")

    lines.append("## 前端调用抽取明细")
    lines.append("")
    lines.append("| method | url | 页面归属 |")
    lines.append("|---|---|---|")
    for fact in sorted(calls, key=lambda f: (f["attrs"]["url"], f["attrs"]["method"])):
        lines.append(
            f"| {fact['attrs']['method']} | `{fact['attrs']['url']}` | {fact['attrs'].get('page_route') or '—'} |"
        )
    lines.append("")

    if crash_notes:
        lines.append("## 残留崩溃式 degraded")
        lines += [f"- {n}" for n in crash_notes]
        lines.append("")

    other = [n for n in notes(spring) + notes(vue) if n not in crash_notes]
    if other:
        lines.append("## 其它 degraded（应可解释）")
        lines += [f"- {n}" for n in other]
        lines.append("")

    (AFTER / "COMPARE.md").write_text("\n".join(lines), encoding="utf-8")
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
