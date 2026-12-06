"""M6 验收：reconcile 分类、安全写回（只标记不删除）、impact 影响面。"""
from __future__ import annotations

import io
import json
import shutil
import sys
from pathlib import Path

import yaml

from kb.cli import main

REPO = Path(__file__).resolve().parent.parent

NODE = {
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
                "snippet_hash": "sha256:" + "4f9c1a2b" * 8,
            }
        ],
    },
    "confidence": "high",
    "valid_from": "2026-03-01",
    "valid_to": None,
    "owner": "order-team",
    "status": "active",
    "external_ids": [],
    "content_hash": "sha256:" + "7d2e4c9a" * 8,
    "version": 1,
    "updated_at": "2026-03-02T09:00:00Z",
    "props": {"trigger": "POST /orders/{id}/approve"},
}


def run(args: list[str], monkeypatch) -> tuple[int, dict]:
    buffer = io.StringIO()
    monkeypatch.setattr(sys, "stdout", buffer)
    code = main(args)
    return code, json.loads(buffer.getvalue())


def make_repo(tmp_path: Path, nodes=None, edges=None, with_source: bool = False) -> Path:
    root = tmp_path / "repo"
    shutil.copytree(REPO / "schema", root / "schema")
    (root / ".kb").mkdir(parents=True)
    shutil.copy(REPO / ".kb" / "policy.yaml", root / ".kb" / "policy.yaml")
    (root / "spec" / "nodes").mkdir(parents=True)
    (root / "spec" / "edges").mkdir(parents=True)
    (root / "spec" / "nodes" / "order.yaml").write_text(
        yaml.safe_dump(
            {"apiVersion": "kb/v1", "kind": "NodeList", "metadata": {"domain": "order"}, "nodes": nodes or [NODE]},
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    (root / "spec" / "edges" / "order.yaml").write_text(
        yaml.safe_dump(
            {"apiVersion": "kb/v1", "kind": "EdgeList", "metadata": {"domain": "order"}, "edges": edges or []},
            sort_keys=False,
            allow_unicode=True,
        ),
        encoding="utf-8",
    )
    if with_source:
        (root / "src").mkdir()
        (root / "src" / "OrderService.java").write_text("class OrderService {}\n", encoding="utf-8")
    return root


def test_orphan_detected(tmp_path, monkeypatch):
    root = make_repo(tmp_path, with_source=False)
    code, env = run(["reconcile", "--root", str(root), "--no-timestamp"], monkeypatch)
    assert code == 0
    assert env["summary"]["metrics"]["orphan_count"] == 1
    assert any(i["code"] == "ORPHAN" for i in env["items"])


def test_unlinked_requirement(tmp_path, monkeypatch):
    req = dict(NODE)
    req.update(
        {
            "id": "REQ-ORDER-APPROVE",
            "type": "requirement",
            "props": {"acceptance_criteria": ["a"]},
            "source": {
                "kind": "ticket",
                "refs": [{"ref_kind": "ticket", "system": "jira", "key": "ORDER-1"}],
            },
        }
    )
    root = make_repo(tmp_path, nodes=[req], with_source=True)
    code, env = run(["reconcile", "--root", str(root), "--no-timestamp"], monkeypatch)
    assert any(i["code"] == "UNLINKED" and i["subject"]["id"] == "REQ-ORDER-APPROVE" for i in env["items"])


def test_write_marks_deprecated_but_never_deletes(tmp_path, monkeypatch):
    root = make_repo(tmp_path, with_source=False)
    code, env = run(["reconcile", "--root", str(root), "--write", "--no-timestamp"], monkeypatch)
    assert code == 0
    assert env["summary"]["metrics"]["written"] == 1
    doc = yaml.safe_load((root / "spec" / "nodes" / "order.yaml").read_text(encoding="utf-8"))
    node = doc["nodes"][0]
    assert node["id"] == "EV-ORDER-APPROVE", "节点被删除了"
    assert node["status"] == "deprecated"
    assert node["valid_to"]
    assert node["version"] == 2


def test_write_is_idempotent(tmp_path, monkeypatch):
    root = make_repo(tmp_path, with_source=False)
    run(["reconcile", "--root", str(root), "--write", "--no-timestamp"], monkeypatch)
    before = (root / "spec" / "nodes" / "order.yaml").read_bytes()
    _, env = run(["reconcile", "--root", str(root), "--write", "--no-timestamp"], monkeypatch)
    assert env["summary"]["metrics"]["written"] == 0
    assert before == (root / "spec" / "nodes" / "order.yaml").read_bytes()


def test_fail_on_orphan_exits_1(tmp_path, monkeypatch):
    root = make_repo(tmp_path, with_source=False)
    code, _ = run(["reconcile", "--root", str(root), "--fail-on", "ORPHAN", "--no-timestamp"], monkeypatch)
    assert code == 1


def test_impact_maps_changed_file_to_nodes(tmp_path, monkeypatch):
    case = {
        "id": "CASE-ORDER-APPROVE-MAIN",
        "type": "case",
        "title": "主流程",
        "domain": "order",
        "source": {"kind": "manual", "refs": [{"ref_kind": "manual", "by": "t", "at": "2026-03-01T00:00:00Z"}]},
        "confidence": "high",
        "valid_from": "2026-03-01",
        "valid_to": None,
        "owner": "order-team",
        "status": "active",
        "external_ids": [],
        "content_hash": "sha256:" + "1a2b3c4d" * 8,
        "version": 1,
        "updated_at": "2026-03-02T09:00:00Z",
        "props": {"priority": "P0"},
    }
    edge = {
        "from": "CASE-ORDER-APPROVE-MAIN",
        "to": "EV-ORDER-APPROVE",
        "predicate": "COVERS",
        "source": {
            "kind": "manual",
            "refs": [{"ref_kind": "manual", "by": "t", "at": "2026-03-01T00:00:00Z"}],
        },
        "confidence": "high",
        "valid_from": "2026-03-01",
        "valid_to": None,
        "status": "active",
        "version": 1,
        "updated_at": "2026-03-02T09:00:00Z",
    }
    root = make_repo(tmp_path, nodes=[NODE, case], edges=[edge], with_source=True)
    code, env = run(["impact", "--root", str(root), "--files", "src/OrderService.java", "--no-timestamp"], monkeypatch)
    assert code == 0
    ids = {i["subject"]["id"] for i in env["items"]}
    assert "EV-ORDER-APPROVE" in ids
    assert "CASE-ORDER-APPROVE-MAIN" in ids, "1 跳邻域内的用例应被影响面带出"
