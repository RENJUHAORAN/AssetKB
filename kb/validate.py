"""校验内核：E001~E011 + W101~W107（契约 §4.2）。

原则：schema 先跑，语义校验只对结构合法的条目执行，避免级联噪音。
"""
from __future__ import annotations

import json
from datetime import date
from pathlib import Path
from typing import Any

import jsonschema

from kb.loader import SpecData, scan_yaml
from kb.model import (
    STRONG_REF_KINDS,
    WEAK_REF_KINDS,
    Violation,
    normalize_snippet,
    pointer_of,
    sha256_tag,
)
from kb.registry import Registry

# 这些类型必须有强证据（代码/契约/流量/DB）才能标 high；
# 用例/oracle/需求/术语以人工确认为权威来源，弱证据允许 high。
STRONG_EVIDENCE_REQUIRED = {
    "api", "event", "resource", "page", "locator", "state", "role", "system", "env", "domain"
}

_VALIDATORS: dict[str, jsonschema.Draft202012Validator] = {}


def _validator(schema_path: Path, cache_key: str) -> jsonschema.Draft202012Validator:
    if cache_key not in _VALIDATORS:
        schema = json.loads(Path(schema_path).read_text(encoding="utf-8"))
        _VALIDATORS[cache_key] = jsonschema.Draft202012Validator(schema)
    return _VALIDATORS[cache_key]


def _today() -> date:
    return date.today()


def _as_date(value: Any) -> date | None:
    try:
        return date.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def _all_refs(item: dict[str, Any]) -> list[dict[str, Any]]:
    refs = ((item.get("source") or {}).get("refs")) or []
    return [r for r in refs if isinstance(r, dict)]


# ---------------------------------------------------------------------------
# 单条规则
# ---------------------------------------------------------------------------
def _check_schema(
    items, validator, kind: str, schema_root: Path, cache_key: str
) -> list[Violation]:
    out: list[Violation] = []
    for item in items:
        for err in validator.iter_errors(item.data):
            out.append(
                Violation(
                    code="E001",
                    message=err.message[:400],
                    subject_type=kind,
                    subject_id=item.id,
                    path=item.path,
                    pointer=pointer_of(err),
                    hint="按 pointer 修字段；结构问题不要靠 override 绕过",
                )
            )
    return out


def _check_evidence(item, kind: str, node_type: str | None = None) -> list[Violation]:
    out: list[Violation] = []
    data = item.data
    refs = _all_refs(data)
    if not refs:
        out.append(
            Violation(
                code="E002",
                message="缺少证据（source.refs 为空）",
                subject_type=kind,
                subject_id=item.id,
                path=item.path,
            )
        )
        return out
    kinds = {r.get("ref_kind") for r in refs}
    # 只有“系统型”资产必须有强证据；用例/oracle/需求 以人工确认为权威来源
    if (
        kind == "node"
        and node_type in STRONG_EVIDENCE_REQUIRED
        and kinds <= WEAK_REF_KINDS
        and data.get("confidence") == "high"
    ):
        out.append(
            Violation(
                code="E002",
                message=f"仅有弱证据 {sorted(k for k in kinds if k)}，不得标 confidence=high",
                subject_type=kind,
                subject_id=item.id,
                path=item.path,
                hint="补代码/契约/流量证据，或降为 medium",
            )
        )
    if "code" in kinds:
        for ref in refs:
            if ref.get("ref_kind") == "code" and not ref.get("snippet_hash"):
                out.append(
                    Violation(
                        code="W106",
                        message="代码证据缺少 snippet_hash，无法做漂移检测",
                        subject_type=kind,
                        subject_id=item.id,
                        path=item.path,
                        severity="warning",
                        blocking=False,
                        evidence=[{"file": ref.get("file"), "line": ref.get("line")}],
                    )
                )
    return out


def _check_id(item, registry: Registry, seen: dict[str, str]) -> list[Violation]:
    out: list[Violation] = []
    data = item.data
    node_id = str(data.get("id", ""))
    if not registry.id_regex.match(node_id):
        out.append(
            Violation(
                code="E003",
                message=f"ID 不匹配规范 {registry.id_regex.pattern}",
                subject_id=node_id or "<empty>",
                path=item.path,
            )
        )
        return out
    if node_id in seen:
        out.append(
            Violation(
                code="E003",
                message=f"ID 重复（另见 {seen[node_id]}）",
                subject_id=node_id,
                path=item.path,
            )
        )
    else:
        seen[node_id] = item.path

    node_type = str(data.get("type", ""))
    prefix = registry.prefix_of(node_type)
    if prefix != "?" and not node_id.startswith(prefix + "-"):
        out.append(
            Violation(
                code="E003",
                message=f"ID 前缀应为 {prefix}-（type={node_type}）",
                subject_id=node_id,
                path=item.path,
            )
        )
    domain = str(data.get("domain", ""))
    segments = node_id.split("-")
    if len(segments) >= 3 and segments[1] != domain.upper():
        out.append(
            Violation(
                code="E003",
                message=f"ID 的 DOMAIN 段应为 {domain.upper()}，实际 {segments[1]}",
                subject_id=node_id,
                path=item.path,
            )
        )
    missing = [p for p in registry.required_props(node_type) if p not in (data.get("props") or {})]
    if missing:
        out.append(
            Violation(
                code="E001",
                message=f"缺少 registry 要求的 props: {', '.join(missing)}",
                subject_id=node_id,
                path=item.path,
                pointer="/props",
            )
        )
    return out


def _check_lifecycle(item, kind: str) -> list[Violation]:
    out: list[Violation] = []
    data = item.data
    start = _as_date(data.get("valid_from"))
    end = _as_date(data.get("valid_to"))
    if start and end and start > end:
        out.append(
            Violation(
                code="E007",
                message=f"valid_from({start}) 晚于 valid_to({end})",
                subject_type=kind,
                subject_id=item.id,
                path=item.path,
            )
        )
    if data.get("status") == "disputed":
        dispute = data.get("dispute") or {}
        if not dispute.get("competing_refs"):
            out.append(
                Violation(
                    code="E008",
                    message="status=disputed 但缺少 dispute.competing_refs（无法裁决）",
                    subject_type=kind,
                    subject_id=item.id,
                    path=item.path,
                )
            )
    today = _today()
    if data.get("confidence") == "low":
        due = _as_date((data.get("review") or {}).get("due"))
        if due and due < today:
            out.append(
                Violation(
                    code="W101",
                    message=f"低置信资产已过复核期（due {due}）",
                    subject_type=kind,
                    subject_id=item.id,
                    path=item.path,
                    severity="warning",
                    blocking=False,
                )
            )
    if end and end < today:
        out.append(
            Violation(
                code="W102",
                message=f"资产已过期（valid_to {end}），确认是否仍在使用",
                subject_type=kind,
                subject_id=item.id,
                path=item.path,
                severity="warning",
                blocking=False,
            )
        )
    return out


def _check_edges(spec: SpecData, registry: Registry) -> list[Violation]:
    out: list[Violation] = []
    node_types = {item.id: str(item.data.get("type", "")) for item in spec.nodes}
    node_domains = {item.id: str(item.data.get("domain", "")) for item in spec.nodes}
    belongs = {
        (e.data.get("from"), e.data.get("to"))
        for e in spec.edges
        if e.data.get("predicate") == "BELONGS_TO"
    }

    for item in spec.edges:
        data = item.data
        predicate = str(data.get("predicate", ""))
        rule = registry.predicates.get(predicate)
        if rule is None:
            out.append(
                Violation(
                    code="E005",
                    message=f"未知谓词 {predicate}",
                    subject_type="edge",
                    subject_id=f"{data.get('from')}->{data.get('to')}",
                    path=item.path,
                )
            )
            continue
        for side in ("from", "to"):
            endpoint = data.get(side)
            if endpoint not in node_types:
                out.append(
                    Violation(
                        code="E004",
                        message=f"悬空引用 {side}={endpoint}（{predicate}）",
                        subject_type="edge",
                        subject_id=str(endpoint),
                        path=item.path,
                        hint="先建节点，或删除该边",
                    )
                )
                continue
            actual = node_types[endpoint]
            if not rule.allows(side, actual):
                allowed = sorted(rule.from_types if side == "from" else rule.to_types)
                out.append(
                    Violation(
                        code="E005",
                        message=f"{predicate} 的 {side} 不允许类型 {actual}，允许 {allowed}",
                        subject_type="edge",
                        subject_id=f"{data.get('from')}->{data.get('to')}",
                        path=item.path,
                    )
                )
        a, b = data.get("from"), data.get("to")
        if a in node_domains and b in node_domains:
            if node_domains[a] != node_domains[b] and (a, b) not in belongs:
                out.append(
                    Violation(
                        code="E010",
                        message=f"跨域引用 {node_domains[a]} -> {node_domains[b]} 未声明 BELONGS_TO",
                        subject_type="edge",
                        subject_id=f"{a}->{b}",
                        path=item.path,
                    )
                )
    return out


def _check_coverage(spec: SpecData) -> list[Violation]:
    out: list[Violation] = []
    covered = {
        e.data.get("to") for e in spec.edges if e.data.get("predicate") == "COVERS"
    }
    linked = set()
    for e in spec.edges:
        linked.add(e.data.get("from"))
        linked.add(e.data.get("to"))
    for item in spec.nodes:
        node_type = item.data.get("type")
        if node_type == "requirement" and item.id not in covered:
            out.append(
                Violation(
                    code="W103",
                    message="需求没有任何 COVERS 入边（覆盖率为 0）",
                    subject_type="node",
                    subject_id=item.id,
                    path=item.path,
                    severity="warning",
                    blocking=False,
                )
            )
        if item.id not in linked:
            out.append(
                Violation(
                    code="W107",
                    message="孤立资产：无任何入边/出边",
                    subject_type="node",
                    subject_id=item.id,
                    path=item.path,
                    severity="warning",
                    blocking=False,
                )
            )
    return out


def _check_external_ids(spec: SpecData) -> list[Violation]:
    out: list[Violation] = []
    seen: dict[tuple[str, str], str] = {}
    for item in spec.nodes:
        for ext in item.data.get("external_ids") or []:
            if not isinstance(ext, dict):
                continue
            key = (str(ext.get("system")), str(ext.get("key")))
            if key in seen and seen[key] != item.id:
                out.append(
                    Violation(
                        code="E011",
                        message=f"{key[0]}:{key[1]} 同时映射到 {seen[key]} 与 {item.id}",
                        subject_id=item.id,
                        path=item.path,
                        hint="一个外部 ID 只能属于一个节点；另一端改用 DERIVED_FROM 表达",
                    )
                )
            seen[key] = item.id
    return out


def _check_drift(spec: SpecData, root: Path) -> tuple[list[Violation], dict[str, int]]:
    out: list[Violation] = []
    stats = {"checked": 0, "unverifiable": 0, "drifted": 0}
    for item in spec.nodes + spec.edges:
        for ref in _all_refs(item.data):
            if ref.get("ref_kind") != "code":
                continue
            expected = ref.get("snippet_hash")
            if not expected:
                continue
            file = Path(ref.get("file", ""))
            path = file if file.is_absolute() else Path(root) / file
            if not path.is_file():
                stats["unverifiable"] += 1
                continue
            try:
                lines = path.read_text(encoding="utf-8").splitlines()
            except (OSError, UnicodeDecodeError):
                stats["unverifiable"] += 1
                continue
            start = int(ref.get("line", 1))
            end = int(ref.get("end_line", start))
            if start < 1 or start > len(lines):
                stats["unverifiable"] += 1
                continue
            snippet = "\n".join(lines[start - 1 : min(end, len(lines))])
            actual = sha256_tag(normalize_snippet(snippet))
            stats["checked"] += 1
            if actual != expected:
                stats["drifted"] += 1
                out.append(
                    Violation(
                        code="E006",
                        message=f"证据漂移：{ref.get('file')}:{start} 的 snippet_hash 不匹配",
                        subject_type="node" if "id" in item.data else "edge",
                        subject_id=item.id,
                        path=item.path,
                        evidence=[
                            {
                                "file": ref.get("file"),
                                "line": start,
                                **({"commit": ref["commit"]} if ref.get("commit") else {}),
                            }
                        ],
                        hint="重跑 kb build --write；纯行号变化可用 --lenient",
                    )
                )
    return out, stats


# ---------------------------------------------------------------------------
# 入口
# ---------------------------------------------------------------------------
def validate_spec(
    *,
    root: Path,
    spec: SpecData,
    registry: Registry,
    schema_root: Path,
    drift: bool = True,
) -> tuple[list[Violation], dict[str, Any]]:
    node_validator = _validator(schema_root / "node.schema.json", "node")
    edge_validator = _validator(schema_root / "edge.schema.json", "edge")

    violations: list[Violation] = list(spec.violations)

    bad_node_ids = {i.id for i in spec.nodes if list(node_validator.iter_errors(i.data))}
    ok_nodes = [i for i in spec.nodes if i.id not in bad_node_ids]

    violations += _check_schema(spec.nodes, node_validator, "node", schema_root, "node")
    violations += _check_schema(spec.edges, edge_validator, "edge", schema_root, "edge")

    seen: dict[str, str] = {}
    for item in ok_nodes:
        violations += _check_id(item, registry, seen)
    for item in ok_nodes + [e for e in spec.edges if e.id not in bad_node_ids]:
        is_node = "id" in item.data
        violations += _check_evidence(
            item, "node" if is_node else "edge", item.data.get("type") if is_node else None
        )
        violations += _check_lifecycle(item, "node" if is_node else "edge")

    violations += _check_edges(spec, registry)
    violations += _check_external_ids(spec)
    violations += _check_coverage(spec)

    metrics: dict[str, Any] = {}
    if drift:
        drift_violations, drift_stats = _check_drift(spec, root)
        violations += drift_violations
        metrics.update({f"drift_{k}": v for k, v in drift_stats.items()})

    total = len(spec.nodes) + len(spec.edges)
    with_strong = sum(
        1
        for item in spec.nodes
        if {r.get("ref_kind") for r in _all_refs(item.data)} & STRONG_REF_KINDS
    )
    low = sum(1 for item in spec.nodes if item.data.get("confidence") == "low")
    metrics["evidence_completeness"] = round(with_strong / len(spec.nodes), 3) if spec.nodes else 0.0
    metrics["low_confidence_ratio"] = round(low / len(spec.nodes), 3) if spec.nodes else 0.0
    return violations, metrics
