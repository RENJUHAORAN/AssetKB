"""G2 缺陷归因：kb run 失败后产出 DEF-* 候选 + FAILED_IN/CAUSED_BY 边建议。

设计原则（与计划一致）：
  - **不自动创建缺陷单**：只产出候选清单，人工确认后才入库（STATUS.md G2 明确要求）
  - **AI 提议 → 人工确认**：triage 产出候选，不写 spec
  - **FAILED_IN(run) + CAUSED_BY(event)** 两条边
  - **确定性**：同输入同输出（P1）

归因流程：
  1. 读 run 结果（哪些 case fail/error）
  2. 按 trace 回溯：CASE → COVERS → API/EVENT
  3. 产出 DEF-* 候选（含建议的节点 + 边）
  4. 输出 JSON 供人工审阅
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from kb.loader import Item, SpecData

# 严重度推断：error → P1（环境/配置问题优先），fail → P2（功能缺陷）
_SEVERITY_MAP = {"error": "P1", "fail": "P2"}


@dataclass
class DefectCandidate:
    """缺陷候选（不自动入库，需人工确认）。"""
    defect_id: str
    severity: str
    run_id: str
    case_id: str
    result: str  # fail / error
    caused_by: list[str]  # 建议的 CAUSED_BY 目标（event/api ID）
    root_cause_hint: str
    detected_by: str = "kb run"
    # 建议的节点 + 边（人工确认后写入 spec）
    node: dict = field(default_factory=dict)
    edges: list[dict] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        return {
            "defect_id": self.defect_id,
            "severity": self.severity,
            "run_id": self.run_id,
            "case_id": self.case_id,
            "result": self.result,
            "caused_by": self.caused_by,
            "root_cause_hint": self.root_cause_hint,
            "detected_by": self.detected_by,
            "confirmed": False,  # 人工确认后改为 true
            "node": self.node,
            "edges": self.edges,
        }


def _find_covers_targets(spec: SpecData, case_id: str) -> list[Item]:
    """经 COVERS 边反查 case 关联的 event/api/page/state 节点。"""
    target_ids: set[str] = set()
    for edge in spec.edges:
        if edge.data.get("predicate") == "COVERS" and edge.data.get("from") == case_id:
            target_ids.add(str(edge.data.get("to")))
    by_id = {item.id: item for item in spec.nodes}
    return [by_id[tid] for tid in sorted(target_ids) if tid in by_id]


def _defect_seed(case_id: str) -> str:
    """从 case_id 推导 defect seed：CASE-ORDER-APPROVE-MAIN → APPROVE-MAIN"""
    parts = case_id.split("-")
    return "-".join(parts[2:]) if len(parts) > 2 else case_id


def triage_failure(
    run_envelope: dict[str, Any],
    spec: SpecData,
    *,
    domain: str | None = None,
) -> list[DefectCandidate]:
    """从 kb run 的结果信封中提取失败用例，产出 DEF-* 候选。

    参数：
      run_envelope: kb run 的 JSON 输出（含 result/oracles/scripts）
      spec: 当前 spec 数据

    返回：
      DefectCandidate 列表（不写 spec，需人工确认后入库）
    """
    run_id = str(run_envelope.get("run_id") or "RUN-UNKNOWN")
    overall = str(run_envelope.get("result") or "")

    # 只在 fail/error 时产出候选
    if overall not in ("fail", "error"):
        return []

    # 从 oracles 提取失败的 case
    candidates: list[DefectCandidate] = []
    seen_cases: set[str] = set()

    oracles = run_envelope.get("oracles") or []
    for oracle in oracles:
        result = str(oracle.get("result") or "")
        if result not in ("fail", "error"):
            continue

        # 从 trace 提取 case_id
        trace = oracle.get("trace") or []
        case_id = None
        for tid in trace:
            tid_str = str(tid)
            if tid_str.startswith("CASE-"):
                case_id = tid_str
                break

        if not case_id or case_id in seen_cases:
            continue
        seen_cases.add(case_id)

        # 查 case 节点获取 domain
        by_id = {item.id: item for item in spec.nodes}
        case_node = by_id.get(case_id)
        case_domain = domain
        if not case_domain and case_node:
            case_domain = case_node.data.get("domain") or "demo"

        # 经 COVERS 边反查关联的 event/api
        covers_targets = _find_covers_targets(spec, case_id)
        caused_by_ids = [
            t.id for t in covers_targets
            if t.data.get("type") in ("event", "api", "page", "resource", "locator")
        ]

        severity = _SEVERITY_MAP.get(result, "P2")
        seed = _defect_seed(case_id)
        defect_id = f"DEF-{str(case_domain).upper()}-{seed}"

        # 构造建议的节点 + 边
        oracle_msg = str(oracle.get("message") or oracle.get("actual") or "")[:200]
        root_cause_hint = f"用例 {case_id} 判定 {result}"
        if oracle_msg:
            root_cause_hint += f": {oracle_msg}"

        node = {
            "id": defect_id,
            "type": "defect",
            "title": f"{case_id} 执行{result}",
            "domain": case_domain,
            "source": {
                "kind": "ticket",
                "refs": [{"ref_kind": "ticket", "system": "kb-run", "key": run_id}],
            },
            "confidence": "medium",
            "valid_from": "2026-05-20",
            "valid_to": None,
            "owner": "kb",
            "status": "active",
            "tags": ["auto-triaged", "needs-review"],
            "external_ids": [],
            "props": {
                "severity": severity,
                "detected_by": "kb run",
                "root_cause": root_cause_hint,
            },
        }

        edges: list[dict] = []
        # FAILED_IN(defect -> run)
        edges.append({
            "from": defect_id,
            "to": run_id,
            "predicate": "FAILED_IN",
            "source": {
                "kind": "code",
                "refs": [{"ref_kind": "code", "file": "kb/triage.py", "line": 1}],
            },
            "confidence": "high",
            "valid_from": "2026-05-20",
            "valid_to": None,
            "status": "active",
        })
        # CAUSED_BY(defect -> event/api)
        for target_id in caused_by_ids:
            edges.append({
                "from": defect_id,
                "to": target_id,
                "predicate": "CAUSED_BY",
                "source": {
                    "kind": "code",
                    "refs": [{"ref_kind": "code", "file": "kb/triage.py", "line": 1}],
                },
                "confidence": "medium",
                "valid_from": "2026-05-20",
                "valid_to": None,
                "status": "active",
            })

        candidates.append(DefectCandidate(
            defect_id=defect_id,
            severity=severity,
            run_id=run_id,
            case_id=case_id,
            result=result,
            caused_by=caused_by_ids,
            root_cause_hint=root_cause_hint,
            node=node,
            edges=edges,
        ))

    return candidates


def triage_from_file(run_file: Path, spec: SpecData, *, domain: str | None = None) -> list[DefectCandidate]:
    """从 kb run 的输出文件读取结果并归因。"""
    envelope = json.loads(run_file.read_text(encoding="utf-8"))
    return triage_failure(envelope, spec, domain=domain)


@dataclass
class ConfirmResult:
    """确认入库结果。"""
    confirmed_count: int
    skipped_count: int
    written_nodes: int
    written_edges: int
    defect_ids: list[str]


def confirm_triage(triage_file: Path, root: Path, *, domain: str | None = None) -> ConfirmResult:
    """读 triage JSON，把 confirmed=true 的候选写入 spec。

    工作流：
      1. kb triage --run-file run.json --out triage.json   （产出候选）
      2. 人工编辑 triage.json，把要入库的候选 confirmed 改为 true
      3. kb triage --confirm triage.json --write             （写入 spec）
    """
    from kb.write import write_spec

    data = json.loads(triage_file.read_text(encoding="utf-8"))
    candidates = data.get("candidates") or []

    confirmed = [c for c in candidates if c.get("confirmed")]
    skipped = [c for c in candidates if not c.get("confirmed")]

    nodes: list[dict] = []
    edges: list[dict] = []
    defect_ids: list[str] = []

    for c in confirmed:
        node = c.get("node")
        if not node:
            continue
        nodes.append(node)
        defect_ids.append(node.get("id", ""))
        for edge in c.get("edges") or []:
            edges.append(edge)

    written_nodes = 0
    written_edges = 0
    if nodes:
        node_domain = domain or nodes[0].get("domain", "demo")
        stats = write_spec(
            root=root,
            domain=node_domain,
            nodes=nodes,
            edges=edges,
            now=None,
        )
        written_nodes = stats.get("nodes_created", 0) + stats.get("nodes_updated", 0)
        written_edges = stats.get("edges_created", 0) + stats.get("edges_updated", 0)

    return ConfirmResult(
        confirmed_count=len(confirmed),
        skipped_count=len(skipped),
        written_nodes=written_nodes,
        written_edges=written_edges,
        defect_ids=defect_ids,
    )


def render_triage_report(candidates: list[DefectCandidate]) -> str:
    """渲染人读的归因报告（Markdown）。"""
    if not candidates:
        return "# 缺陷归因报告\n\n无失败用例，不需要归因。\n"

    lines = ["# 缺陷归因报告", ""]
    lines.append(f"共 {len(candidates)} 个候选缺陷（需人工确认后入库）")
    lines.append("")
    lines.append("| 缺陷 ID | 严重度 | 用例 | 结果 | 根因提示 | CAUSED_BY |")
    lines.append("|---|---|---|---|---|---|")
    for c in candidates:
        caused = ", ".join(c.caused_by) if c.caused_by else "(无)"
        lines.append(f"| {c.defect_id} | {c.severity} | {c.case_id} | {c.result} | {c.root_cause_hint[:60]} | {caused} |")
    lines.append("")
    lines.append("## 确认入库步骤")
    lines.append("")
    lines.append("1. 编辑 triage.json，把要入库的候选 `confirmed` 改为 `true`")
    lines.append("2. 执行入库：`kb triage --confirm triage.json --write`")
    lines.append("3. 不确认的候选保持 `confirmed: false`，不会入库")
    return "\n".join(lines)
