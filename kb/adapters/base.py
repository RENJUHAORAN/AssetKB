"""适配器基类与公共工具：只产 facts，不产节点。"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Protocol

from kb.model import fact_id as make_fact_id
from kb.model import normalize_snippet, sha256_tag


@dataclass
class AdapterMeta:
    name: str
    version: str
    language: str
    frameworks: list[str] = field(default_factory=list)
    capabilities: list[str] = field(default_factory=list)
    coverage: dict[str, float] = field(default_factory=dict)


class Adapter(Protocol):
    meta: AdapterMeta

    def extract(self, options: dict[str, Any]) -> dict[str, Any]:
        ...


def snippet_hash(path: Path, line: int, end_line: int | None = None) -> str | None:
    try:
        lines = Path(path).read_text(encoding="utf-8").splitlines()
    except (OSError, UnicodeDecodeError):
        return None
    if line < 1 or line > len(lines):
        return None
    end = end_line or line
    return sha256_tag(normalize_snippet("\n".join(lines[line - 1 : min(end, len(lines))])))


def code_evidence(
    rel: str,
    line: int,
    commit: str,
    end_line: int | None = None,
    abs_path: Path | str | None = None,
) -> dict:
    """rel 是写进 spec 的展示路径；abs_path 用于读文件算 hash（两者常不同）。"""
    ref: dict[str, Any] = {"ref_kind": "code", "file": str(rel).replace("\\", "/"), "line": line}
    if end_line:
        ref["end_line"] = end_line
    if commit:
        ref["commit"] = commit
    digest = snippet_hash(Path(abs_path or rel), line, end_line)
    if digest:
        ref["snippet_hash"] = digest
    return ref


def make_fact(
    *,
    kind: str,
    evidence: list[dict],
    attrs: dict,
    id_seed: str | None = None,
    node_type: str | None = None,
    confidence: str = "high",
    source_symbol: str | None = None,
) -> dict:
    if not evidence:
        raise ValueError(f"fact {kind} 缺少证据")
    fact: dict[str, Any] = {
        "fact_id": make_fact_id(kind, evidence, attrs, id_seed),
        "kind": kind,
        "confidence": confidence,
        "evidence": evidence,
        "attrs": attrs,
    }
    if id_seed and node_type:
        fact["subject_hint"] = {"type": node_type, "id_seed": id_seed}
    if source_symbol:
        fact["source_symbol"] = source_symbol
    return fact


def facts_document(
    meta: AdapterMeta,
    *,
    root: str,
    commit: str,
    facts: list[dict],
    degraded: dict | None = None,
) -> dict:
    document: dict[str, Any] = {
        "schema_version": "1.0",
        "adapter": {
            "name": meta.name,
            "version": meta.version,
            "language": meta.language,
            "frameworks": list(meta.frameworks),
            "capabilities": sorted(set(meta.capabilities)),
            "coverage": dict(sorted(meta.coverage.items())),
        },
        "repo": {"root": root, "commit": commit or "0" * 7},
        "facts": sorted(facts, key=lambda f: f["fact_id"]),
    }
    if degraded:
        document["degraded"] = degraded
    return document
