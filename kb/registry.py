"""registry.yaml -> 语义规则对象。

schema 管结构，这里管语义：ID 前缀、必填 props、边端点矩阵、合成映射。
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass(frozen=True)
class NodeTypeRule:
    name: str
    prefix: str
    props_required: tuple[str, ...]
    props_optional: tuple[str, ...]
    evidence: tuple[str, ...]
    desc: str


@dataclass(frozen=True)
class PredicateRule:
    name: str
    from_types: frozenset[str]
    to_types: frozenset[str]
    desc: str

    def allows(self, side: str, node_type: str) -> bool:
        allowed = self.from_types if side == "from" else self.to_types
        return "any" in allowed or node_type in allowed


@dataclass
class Registry:
    node_types: dict[str, NodeTypeRule]
    predicates: dict[str, PredicateRule]
    id_regex: re.Pattern[str]
    source_precedence: tuple[str, ...]
    min_refs: int
    synthesis_fact_to_node: dict[str, str]
    synthesis_edge_rules: list[dict[str, Any]]
    version: str

    # -- 便捷查询 ---------------------------------------------------------
    def prefix_of(self, node_type: str) -> str:
        rule = self.node_types.get(node_type)
        return rule.prefix if rule else "?"

    def type_of_prefix(self, prefix: str) -> str | None:
        for name, rule in self.node_types.items():
            if rule.prefix == prefix:
                return name
        return None

    def required_props(self, node_type: str) -> tuple[str, ...]:
        rule = self.node_types.get(node_type)
        return rule.props_required if rule else ()

    def allowed_ref_kinds(self, node_type: str) -> frozenset[str]:
        rule = self.node_types.get(node_type)
        return frozenset(rule.evidence) if rule else frozenset()

    @classmethod
    def load(cls, path: Path) -> "Registry":
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
        node_types: dict[str, NodeTypeRule] = {}
        for name, spec in (data.get("node_types") or {}).items():
            node_types[name] = NodeTypeRule(
                name=name,
                prefix=spec["prefix"],
                props_required=tuple(spec.get("props_required") or ()),
                props_optional=tuple(spec.get("props_optional") or ()),
                evidence=tuple(spec.get("evidence") or ("manual",)),
                desc=spec.get("desc", ""),
            )
        predicates: dict[str, PredicateRule] = {}
        for name, spec in (data.get("predicates") or {}).items():
            predicates[name] = PredicateRule(
                name=name,
                from_types=frozenset(spec.get("from") or []),
                to_types=frozenset(spec.get("to") or []),
                desc=spec.get("desc", ""),
            )
        id_rules = data.get("id_rules") or {}
        evidence_rules = data.get("evidence_rules") or {}
        synthesis = data.get("synthesis") or {}
        return cls(
            node_types=node_types,
            predicates=predicates,
            id_regex=re.compile(id_rules.get("regex", r"^[A-Z]{2,10}(-[A-Z][A-Z0-9]*)+(-[0-9]{1,3})?$")),
            source_precedence=tuple(data.get("source_precedence") or ()),
            min_refs=int(evidence_rules.get("min_refs", 1)),
            synthesis_fact_to_node=dict(synthesis.get("fact_to_node") or {}),
            synthesis_edge_rules=list(synthesis.get("edge_rules") or []),
            version=str(data.get("registry_version", "0")),
        )

    def precedence_rank(self, kind: str) -> int:
        try:
            return self.source_precedence.index(kind)
        except ValueError:
            return len(self.source_precedence) + 1
