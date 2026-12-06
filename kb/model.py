"""数据模型、规范化与哈希。所有确定性规则集中在此。"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from typing import Any, Iterable

# ---------------------------------------------------------------------------
# 序列化顺序（契约 §1：固定 key 顺序 -> 字节可 diff）
# ---------------------------------------------------------------------------
NODE_KEY_ORDER = [
    "id", "type", "title", "domain", "source", "confidence", "review",
    "valid_from", "valid_to", "owner", "status", "dispute", "tags",
    "external_ids", "content_hash", "version", "updated_at", "props",
]
EDGE_KEY_ORDER = [
    "from", "to", "predicate", "assert", "attrs", "source", "confidence",
    "valid_from", "valid_to", "status", "version", "updated_at",
]
REPORT_KEY_ORDER = [
    "schema_version", "command", "status", "generated_at", "root", "scope",
    "summary", "items", "degraded_sources",
]

# content_hash 只覆盖语义字段：不含 version / updated_at / content_hash 本身
SEMANTIC_NODE_KEYS = [k for k in NODE_KEY_ORDER if k not in {"version", "updated_at", "content_hash"}]
SEMANTIC_EDGE_KEYS = [k for k in EDGE_KEY_ORDER if k not in {"version", "updated_at"}]

SEVERITY_RANK = {"error": 0, "warning": 1, "info": 2}

ERROR_CODES = {
    "E001": "SCHEMA_INVALID",
    "E002": "EVIDENCE_MISSING",
    "E003": "ID_INVALID",
    "E004": "REF_DANGLING",
    "E005": "PREDICATE_ENDPOINT_INVALID",
    "E006": "DRIFT_DETECTED",
    "E007": "LIFECYCLE_INVALID",
    "E008": "DISPUTE_INCOMPLETE",
    "E010": "DOMAIN_SCOPE_VIOLATION",
    "E011": "EXTERNAL_ID_CONFLICT",
    "E012": "ORAC_COMPILE_FAILED",
    "W101": "LOW_CONFIDENCE_UNREVIEWED",
    "W102": "EXPIRED_ASSET",
    "W103": "COVERAGE_GAP",
    "W104": "STALE_LOCATOR",
    "W105": "AMBIGUOUS_GLOSSARY",
    "W106": "EVIDENCE_HASH_WEAK",
    "W107": "ORPHAN_ASSET",
}

WEAK_REF_KINDS = {"doc", "ticket", "manual"}
STRONG_REF_KINDS = {"code", "openapi", "traffic", "db"}


def canonical(obj: Any) -> str:
    """稳定的 JSON 表示：键排序、无多余空白、UTF-8 原样。"""
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_tag(text: str) -> str:
    return "sha256:" + sha256_hex(text)


def semantic_hash(data: dict[str, Any], keys: Iterable[str]) -> str:
    payload = {k: data[k] for k in keys if k in data}
    return sha256_tag(canonical(payload))


def node_hash(node: dict[str, Any]) -> str:
    return semantic_hash(node, SEMANTIC_NODE_KEYS)


def edge_hash(edge: dict[str, Any]) -> str:
    return semantic_hash(edge, SEMANTIC_EDGE_KEYS)


_WS = re.compile(r"\s+")
_LINE_COMMENT = re.compile(r"//.*$")
_BLOCK_COMMENT = re.compile(r"/\*.*?\*/", re.S)


def normalize_snippet(text: str) -> str:
    """归一化源码片段：去块注释、行注释、折叠空白。用于 snippet_hash。"""
    text = _BLOCK_COMMENT.sub(" ", text)
    text = "\n".join(_LINE_COMMENT.sub("", line) for line in text.splitlines())
    return _WS.sub(" ", text).strip()


def fact_id(kind: str, evidence: list[dict], attrs: dict, id_seed: str | None) -> str:
    """facts 的稳定主键：kind + 证据 + 属性 的哈希。同输入必同 ID。"""
    payload = canonical({"kind": kind, "evidence": evidence, "attrs": attrs, "seed": id_seed})
    return f"{kind}:{sha256_hex(payload)[:12]}"


def ordered(data: dict[str, Any], key_order: list[str]) -> dict[str, Any]:
    """按契约顺序重排键；未知键追加在尾部（保持确定性：按名字排序）。"""
    out: dict[str, Any] = {}
    for key in key_order:
        if key in data:
            out[key] = data[key]
    for key in sorted(k for k in data if k not in key_order):
        out[key] = data[key]
    return out


# ---------------------------------------------------------------------------
# 违规项 / 报告项
# ---------------------------------------------------------------------------
@dataclass
class Violation:
    code: str
    message: str
    subject_type: str = "node"
    subject_id: str = "<unknown>"
    severity: str = "error"
    path: str | None = None
    pointer: str | None = None
    evidence: list[dict] = field(default_factory=list)
    hint: str | None = None
    blocking: bool = True

    def sort_key(self) -> tuple:
        return (
            SEVERITY_RANK.get(self.severity, 9),
            self.code,
            self.subject_type,
            self.subject_id,
            self.path or "",
            self.message,
        )

    def to_item(self) -> dict[str, Any]:
        item: dict[str, Any] = {
            "code": self.code,
            "severity": self.severity,
            "message": self.message,
            "subject": {"type": self.subject_type, "id": self.subject_id},
        }
        if self.path:
            item["path"] = self.path
        if self.pointer:
            item["pointer"] = self.pointer
        if self.evidence:
            item["evidence"] = self.evidence
        if self.hint:
            item["hint"] = self.hint
        if not self.blocking:
            item["blocking"] = False
        return item


def pointer_of(err: Any) -> str:
    parts = [str(p) for p in err.path]
    return "/" + "/".join(parts) if parts else "/"
