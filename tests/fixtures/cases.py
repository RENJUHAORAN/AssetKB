"""负例夹具：每个错误码一个最小复现（契约 §4.2 / §10）。"""
from __future__ import annotations

import copy
import json
from pathlib import Path

import yaml

HASH_A = "sha256:" + "4f9c1a2b" * 8
HASH_B = "sha256:" + "7d2e4c9a" * 8

BASE_NODE = {
    "id": "EV-ORDER-APPROVE",
    "type": "event",
    "title": "订单审批",
    "domain": "order",
    "source": {
        "kind": "code",
        "refs": [
            {
                "ref_kind": "code",
                "file": "src/OrderService.java",
                "line": 1,
                "snippet_hash": HASH_A,
            }
        ],
    },
    "confidence": "high",
    "valid_from": "2026-03-01",
    "valid_to": None,
    "owner": "order-team",
    "status": "active",
    "external_ids": [],
    "content_hash": HASH_B,
    "version": 1,
    "updated_at": "2026-03-02T09:00:00Z",
    "props": {"trigger": "POST /orders/{id}/approve"},
}

BASE_EDGE = {
    "from": "EV-ORDER-APPROVE",
    "to": "EV-ORDER-APPROVE",
    "predicate": "TRIGGERS",
    "source": {"kind": "code", "refs": [{"ref_kind": "code", "file": "src/x.java", "line": 1}]},
    "confidence": "medium",
    "valid_from": "2026-03-01",
    "valid_to": None,
    "status": "active",
    "version": 1,
    "updated_at": "2026-03-02T09:00:00Z",
}


def node(**patch) -> dict:
    data = copy.deepcopy(BASE_NODE)
    data.update(patch)
    return data


def edge(**patch) -> dict:
    data = copy.deepcopy(BASE_EDGE)
    data.update(patch)
    return data


def write_repo(
    root: Path,
    nodes: list[dict],
    edges: list[dict] | None = None,
    *,
    raw_nodes: str | None = None,
    files: dict[str, str] | None = None,
    with_edges_dir: bool = True,
) -> Path:
    (root / "spec" / "nodes").mkdir(parents=True, exist_ok=True)
    if with_edges_dir:
        (root / "spec" / "edges").mkdir(parents=True, exist_ok=True)
    if raw_nodes is not None:
        (root / "spec" / "nodes" / "order.yaml").write_text(raw_nodes, encoding="utf-8")
    else:
        (root / "spec" / "nodes" / "order.yaml").write_text(
            yaml.safe_dump(
                {"apiVersion": "kb/v1", "kind": "NodeList", "metadata": {"domain": "order"}, "nodes": nodes},
                sort_keys=False,
                allow_unicode=True,
            ),
            encoding="utf-8",
        )
    if with_edges_dir:
        (root / "spec" / "edges" / "order.yaml").write_text(
            yaml.safe_dump(
                {"apiVersion": "kb/v1", "kind": "EdgeList", "metadata": {"domain": "order"}, "edges": edges or []},
                sort_keys=False,
                allow_unicode=True,
            ),
            encoding="utf-8",
        )
    for name, content in (files or {}).items():
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    return root


def link_schemas(repo_root: Path, source_root: Path) -> None:
    """把 schema/ 与 policy 复制进临时仓库（kb 从 --root 下读）。"""
    import shutil

    shutil.copytree(source_root / "schema", repo_root / "schema", dirs_exist_ok=True)
    (repo_root / ".kb").mkdir(exist_ok=True)
    shutil.copy(source_root / ".kb" / "policy.yaml", repo_root / ".kb" / "policy.yaml")


def cases() -> list[dict]:
    """每个负例：期望码 + 期望对象 + 构造方式。"""
    other = node(id="EV-ORDER-REFUND", title="退款")
    return [
        {
            "name": "E001-missing-owner",
            "code": "E001",
            "subject": "EV-ORDER-APPROVE",
            "nodes": [{k: v for k, v in node().items() if k != "owner"}],
            "edges": [],
        },
        {
            "name": "E001-unquoted-date",
            "code": "E001",
            "subject": "order.yaml",
            "raw_nodes": (
                "apiVersion: kb/v1\nnodes:\n  - id: EV-ORDER-APPROVE\n"
                "    type: event\n    valid_from: 2026-03-01\n"
            ),
            "edges": [],
        },
        {
            "name": "E002-weak-evidence-high",
            "code": "E002",
            "subject": "API-ORDER-APPROVE",
            "nodes": [
                node(
                    id="API-ORDER-APPROVE",
                    type="api",
                    props={"method": "POST", "path": "/x"},
                    source={
                        "kind": "manual",
                        "refs": [{"ref_kind": "manual", "by": "t", "at": "2026-03-01T00:00:00Z"}],
                    },
                )
            ],
            "edges": [],
        },
        {
            "name": "E003-prefix-mismatch",
            "code": "E003",
            "subject": "API-ORDER-APPROVE",
            "nodes": [node(id="API-ORDER-APPROVE", type="event")],
            "edges": [],
        },
        {
            "name": "E003-duplicate-id",
            "code": "E003",
            "subject": "EV-ORDER-APPROVE",
            "nodes": [node(), node(id="EV-ORDER-APPROVE", title="重复")],
            "edges": [],
        },
        {
            "name": "E003-domain-segment",
            "code": "E003",
            "subject": "EV-SALES-APPROVE",
            "nodes": [node(id="EV-SALES-APPROVE")],
            "edges": [],
        },
        {
            "name": "E004-dangling",
            "code": "E004",
            "subject": "EV-ORDER-MISSING",
            "nodes": [node()],
            "edges": [edge(to="EV-ORDER-MISSING")],
        },
        {
            "name": "E005-predicate-endpoint",
            "code": "E005",
            "subject": "EV-ORDER-APPROVE->EV-ORDER-REFUND",
            "nodes": [node(), other],
            "edges": [edge(predicate="COVERS", to="EV-ORDER-REFUND")],
        },
        {
            "name": "E006-drift",
            "code": "E006",
            "subject": "EV-ORDER-APPROVE",
            "nodes": [node()],
            "edges": [],
            "files": {"src/OrderService.java": "class OrderService { /* changed */ }\n"},
            "drift": True,
        },
        {
            "name": "E007-lifecycle",
            "code": "E007",
            "subject": "EV-ORDER-APPROVE",
            "nodes": [node(status="deprecated", valid_to="2020-01-01")],
            "edges": [],
        },
        {
            "name": "E008-dispute",
            "code": "E008",
            "subject": "EV-ORDER-APPROVE",
            "nodes": [
                node(
                    status="disputed",
                    dispute={"reason": "两处代码不一致", "raised_at": "2026-03-01T00:00:00Z"},
                )
            ],
            "edges": [],
        },
        {
            "name": "E010-cross-domain",
            "code": "E010",
            "subject": "EV-ORDER-APPROVE->EV-SALES-APPROVE",
            "nodes": [node(), node(id="EV-SALES-APPROVE", domain="sales")],
            "edges": [edge(predicate="TRIGGERS", to="EV-SALES-APPROVE")],
        },
        {
            "name": "E011-external-id-conflict",
            "code": "E011",
            "subject": "EV-ORDER-REFUND",
            "nodes": [
                node(external_ids=[{"system": "jira", "key": "ORDER-1"}]),
                other | {"external_ids": [{"system": "jira", "key": "ORDER-1"}]},
            ],
            "edges": [],
        },
    ]


def dump(obj) -> str:
    return json.dumps(obj, ensure_ascii=False)
