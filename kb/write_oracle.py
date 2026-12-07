"""Oracle 编写辅助：从 CASE 的 expected 结果生成 assert 表达式。

设计原则：
  - **规则映射**（硬编码）：自然语言 → assert 表达式，确定性（P1）
  - **AST 白名单校验**：生成的表达式必须过 compile_oracle，不过 = 生成失败（E012）
  - **自动连 ASSERTS 边**：ORAC → CASE

规则映射示例：
  "状态 = APPROVED"      → $.state == 'APPROVED'
  "HTTP 200"             → $.status == 200
  "返回错误码 INVALID"    → $.code == 'INVALID'
  "列表非空"              → len($.items) > 0
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from kb.loader import Item, SpecData
from kb.oracle import compile_oracle, OracleCompileError

WRITE_ORACLE_VERSION = "0.1.0"

# 规则映射表：(正则, JSONPath, 转换函数)
_RULES: list[tuple[re.Pattern, str, Any]] = [
    # "状态 = APPROVED" / "状态为 APPROVED"
    (re.compile(r"状态\s*[=为是]\s*(\w+)", re.IGNORECASE), "$.state", lambda m: f"'{m.group(1)}'"),
    # "HTTP 200" / "状态码 200"
    (re.compile(r"(?:HTTP|状态码|status)\s*(\d+)", re.IGNORECASE), "$.status", lambda m: m.group(1)),
    # "返回错误码 XXX" / "code = XXX"
    (re.compile(r"(?:错误码|code)\s*[=为是]?\s*(\w+)", re.IGNORECASE), "$.code", lambda m: f"'{m.group(1)}'"),
    # "列表非空" / "items 非空"
    (re.compile(r"(?:列表|items|结果)\s*(?:非空|不为空|>0)", re.IGNORECASE), "$.items", None),
    # "字段 X = Y"
    (re.compile(r"(\w+)\s*[=为是]\s*(\w+)", re.IGNORECASE), None, None),
]


@dataclass
class OracleDraft:
    """生成的 oracle 草稿。"""
    oracle_id: str
    case_id: str
    expression: str
    source_text: str  # 来自哪条 expected
    compiled: bool  # 是否通过 AST 编译
    error: str = ""


@dataclass
class WriteOracleResult:
    """Oracle 编写结果。"""
    case_id: str
    domain: str
    drafts: list[OracleDraft] = field(default_factory=list)
    nodes: list[dict] = field(default_factory=list)
    edges: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


def _map_to_expression(text: str) -> str | None:
    """把一条 expected 文本映射为 assert 表达式。"""
    for pattern, path, transform in _RULES:
        match = pattern.search(text)
        if not match:
            continue

        # 列表非空 → len($.items) > 0
        if transform is None and path:
            return f"len({path}) > 0"

        # 有 JSONPath 和转换函数
        if path and transform:
            value = transform(match)
            return f"{path} == {value}"

        # 字段 X = Y → $.X == 'Y'
        if match.lastindex and match.lastindex >= 2:
            field_name = match.group(1).lower()
            value = match.group(2)
            # 数值不加引号
            if value.isdigit():
                return f"$.{field_name} == {value}"
            return f"$.{field_name} == '{value}'"

    return None


def write_oracle(
    spec: SpecData,
    case_id: str,
    *,
    domain: str | None = None,
    owner: str = "kb",
) -> WriteOracleResult:
    """从 CASE 的 expected 生成 assert oracle。

    返回 WriteOracleResult（含 ORAC 节点 + ASSERTS 边），不写盘。
    """
    by_id = {item.id: item for item in spec.nodes}
    case = by_id.get(case_id)
    if case is None:
        raise ValueError(f"case 不存在: {case_id}")
    if case.data.get("type") != "case":
        raise ValueError(f"{case_id} 不是 case 类型")

    domain = domain or case.data.get("domain") or "demo"
    expected = (case.data.get("props") or {}).get("expected") or []

    result = WriteOracleResult(case_id=case_id, domain=domain)

    seen_exprs: set[str] = set()
    for idx, exp_text in enumerate(expected, 1):
        expr = _map_to_expression(str(exp_text))
        if not expr:
            result.notes.append(f"expected [{idx}] '{exp_text[:40]}' 无法映射为 assert 表达式")
            continue

        if expr in seen_exprs:
            continue
        seen_exprs.add(expr)

        # AST 白名单编译校验
        compiled = False
        error = ""
        try:
            compile_oracle(expr)
            compiled = True
        except OracleCompileError as exc:
            error = str(exc)

        # 生成 ORAC ID
        case_seed = case_id.split("-", 2)[-1] if "-" in case_id else case_id
        oracle_id = f"ORAC-{domain.upper()}-{case_seed}-{idx}"

        draft = OracleDraft(
            oracle_id=oracle_id,
            case_id=case_id,
            expression=expr,
            source_text=str(exp_text),
            compiled=compiled,
            error=error,
        )
        result.drafts.append(draft)

        # 只为编译成功的生成节点 + 边
        if compiled:
            result.nodes.append({
                "id": oracle_id,
                "type": "oracle",
                "title": f"断言: {expr}",
                "domain": domain,
                "source": {
                    "kind": "manual",
                    "refs": [{"ref_kind": "manual", "by": "kb-write-oracle",
                               "at": "2026-05-20T00:00:00Z",
                               "note": f"由 kb write-oracle v{WRITE_ORACLE_VERSION} 从 '{exp_text[:40]}' 生成"}],
                },
                "confidence": "high",
                "valid_from": "2026-05-20",
                "valid_to": None,
                "owner": owner,
                "status": "active",
                "tags": ["auto-generated"],
                "external_ids": [],
                "props": {
                    "kind": "assert",
                    "fields": [expr],
                    "message": f"从 expected '{exp_text[:60]}' 自动生成",
                },
            })
            result.edges.append({
                "from": oracle_id,
                "to": case_id,
                "predicate": "ASSERTS",
                "source": {"kind": "code", "refs": [{"ref_kind": "code", "file": "kb/write_oracle.py", "line": 1}]},
                "confidence": "high",
                "valid_from": "2026-05-20",
                "valid_to": None,
                "status": "active",
            })

    result.notes.append(f"生成 {len(result.drafts)} 个 oracle 草稿（{sum(1 for d in result.drafts if d.compiled)} 个编译通过）")
    return result
