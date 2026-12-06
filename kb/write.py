"""稳定落盘：固定 key 顺序、content_hash、仅内容变化时 version+1（契约 §5 M2）。"""
from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from kb.loader import load_spec
from kb.model import (
    EDGE_KEY_ORDER,
    NODE_KEY_ORDER,
    edge_hash,
    node_hash,
    ordered,
)

HEADER = "# 由 kb build 自动生成，请勿手工修改；人工校准写在 overrides/ 下。\n"


def _dump(document: dict[str, Any]) -> str:
    body = yaml.safe_dump(
        document,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=200,
    )
    return HEADER + body


def _existing(root: Path) -> tuple[dict[str, dict], dict[tuple, dict]]:
    spec = load_spec(root)
    nodes = {i.id: i.data for i in spec.nodes}
    edges = {
        (e.data.get("from"), e.data.get("predicate"), e.data.get("to")): e.data for e in spec.edges
    }
    return nodes, edges


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def stamp_nodes(
    nodes: list[dict], existing: dict[str, dict], now: str, lenient: bool = False
) -> tuple[list[dict], dict[str, int]]:
    stats = {"created": 0, "updated": 0, "unchanged": 0}
    out: list[dict] = []
    for raw in nodes:
        node = dict(raw)
        new_hash = node_hash(node)
        node["content_hash"] = new_hash
        previous = existing.get(node["id"])
        if previous is None:
            node["version"] = 1
            node["updated_at"] = now
            stats["created"] += 1
        elif previous.get("content_hash") == new_hash:
            node["version"] = previous.get("version", 1)
            node["updated_at"] = previous.get("updated_at", now)
            stats["unchanged"] += 1
        else:
            node["version"] = int(previous.get("version", 1)) + 1
            node["updated_at"] = now
            stats["updated"] += 1
        out.append(ordered(node, NODE_KEY_ORDER))
    out.sort(key=lambda n: n["id"])
    return out, stats


def stamp_edges(
    edges: list[dict], existing: dict[tuple, dict], now: str
) -> tuple[list[dict], dict[str, int]]:
    stats = {"created": 0, "updated": 0, "unchanged": 0}
    out: list[dict] = []
    for raw in edges:
        edge = dict(raw)
        key = (edge["from"], edge["predicate"], edge["to"])
        new_hash = edge_hash(edge)
        previous = existing.get(key)
        if previous is None:
            edge["version"] = 1
            edge["updated_at"] = now
            stats["created"] += 1
        elif edge_hash(previous) == new_hash:
            edge["version"] = previous.get("version", 1)
            edge["updated_at"] = previous.get("updated_at", now)
            stats["unchanged"] += 1
        else:
            edge["version"] = int(previous.get("version", 1)) + 1
            edge["updated_at"] = now
            stats["updated"] += 1
        out.append(ordered(edge, EDGE_KEY_ORDER))
    out.sort(key=lambda e: (e["from"], e["predicate"], e["to"]))
    return out, stats


def read_back(root: Path) -> Any:
    """给测试与 reconcile 用：把刚写的 spec 读回来。"""
    return load_spec(root)


def write_spec(
    *,
    root: Path,
    domain: str,
    nodes: list[dict],
    edges: list[dict],
    now: str | None = None,
) -> dict[str, Any]:
    root = Path(root)
    now = now or _now()
    old_nodes, old_edges = _existing(root)
    nodes, nstats = stamp_nodes(nodes, old_nodes, now)
    edges, estats = stamp_edges(edges, old_edges, now)

    nodes_dir = root / "spec" / "nodes"
    edges_dir = root / "spec" / "edges"
    nodes_dir.mkdir(parents=True, exist_ok=True)
    edges_dir.mkdir(parents=True, exist_ok=True)

    node_doc = {
        "apiVersion": "kb/v1",
        "kind": "NodeList",
        "metadata": {"domain": domain},
        "nodes": nodes,
    }
    edge_doc = {
        "apiVersion": "kb/v1",
        "kind": "EdgeList",
        "metadata": {"domain": domain},
        "edges": edges,
    }
    (nodes_dir / f"{domain}.yaml").write_text(_dump(node_doc), encoding="utf-8")
    (edges_dir / f"{domain}.yaml").write_text(_dump(edge_doc), encoding="utf-8")

    index = {
        n["id"]: {"file": f"spec/nodes/{domain}.yaml", "type": n["type"]} for n in nodes
    }
    (root / "spec" / "index.json").write_text(
        json.dumps(dict(sorted(index.items())), ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    return {
        "nodes": len(nodes),
        "edges": len(edges),
        "nodes_created": nstats["created"],
        "nodes_updated": nstats["updated"],
        "nodes_unchanged": nstats["unchanged"],
        "edges_created": estats["created"],
        "edges_updated": estats["updated"],
        "edges_unchanged": estats["unchanged"],
    }
