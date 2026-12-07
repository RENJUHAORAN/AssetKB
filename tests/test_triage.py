"""G2 缺陷归因测试：kb run 失败 → DEF-* 候选 + FAILED_IN/CAUSED_BY 边建议。

覆盖：
  1. fail 结果 → 产出 DEF-* 候选
  2. error 结果 → 产出 DEF-* 候选（severity P1）
  3. pass 结果 → 无候选
  4. 候选含 FAILED_IN(run) + CAUSED_BY(event) 边
  5. 不自动入库（只产出候选）
  6. 确定性：同输入同输出
  7. render_triage_report 输出 Markdown
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from kb.triage import (
    DefectCandidate,
    triage_failure,
    render_triage_report,
)
from kb.loader import Item, SpecData

REPO = Path(__file__).resolve().parent.parent


def _make_spec() -> SpecData:
    """构造一个含 CASE/API/EVENT 的 spec。"""
    nodes = [
        Item(data={
            "id": "CASE-ORDER-APPROVE-MAIN",
            "type": "case",
            "domain": "order",
            "props": {"priority": "P0", "steps": ["POST /orders/{id}/approve"], "expected": ["HTTP 200"]},
        }, path="spec/nodes/order.yaml"),
        Item(data={
            "id": "API-ORDER-APPROVE",
            "type": "api",
            "domain": "order",
            "props": {"method": "POST", "path": "/orders/{id}/approve"},
        }, path="spec/nodes/order.yaml"),
        Item(data={
            "id": "EV-ORDER-APPROVE",
            "type": "event",
            "domain": "order",
            "props": {"trigger": "POST /orders/{id}/approve"},
        }, path="spec/nodes/order.yaml"),
    ]
    edges = [
        Item(data={
            "id": "edge-1",
            "from": "CASE-ORDER-APPROVE-MAIN",
            "to": "API-ORDER-APPROVE",
            "predicate": "COVERS",
        }, path="spec/edges/order.yaml"),
        Item(data={
            "id": "edge-2",
            "from": "CASE-ORDER-APPROVE-MAIN",
            "to": "EV-ORDER-APPROVE",
            "predicate": "COVERS",
        }, path="spec/edges/order.yaml"),
    ]
    return SpecData(nodes=nodes, edges=edges, violations=[], degraded=[], files=[])


def _make_run_envelope(result: str, case_id: str = "CASE-ORDER-APPROVE-MAIN") -> dict:
    return {
        "schema_version": "1.0",
        "command": "run",
        "run_id": "RUN-ORDER-T20260520-001",
        "result": result,
        "oracles": [
            {
                "oracle_id": "ORAC-ORDER-APPROVE-STATE",
                "result": result,
                "message": f"判定 {result}: $.state != 'APPROVED'",
                "trace": [case_id, "REQ-ORDER-APPROVE"],
            }
        ],
        "scripts": [],
        "skipped": [],
    }


def test_fail_produces_defect_candidate():
    """fail 结果 → 产出 DEF-* 候选。"""
    spec = _make_spec()
    envelope = _make_run_envelope("fail")
    candidates = triage_failure(envelope, spec)

    assert len(candidates) == 1
    c = candidates[0]
    assert c.defect_id.startswith("DEF-ORDER-")
    assert c.severity == "P2"
    assert c.run_id == "RUN-ORDER-T20260520-001"
    assert c.case_id == "CASE-ORDER-APPROVE-MAIN"
    assert c.result == "fail"


def test_error_produces_p1_defect():
    """error 结果 → severity P1（环境问题优先）。"""
    spec = _make_spec()
    envelope = _make_run_envelope("error")
    candidates = triage_failure(envelope, spec)

    assert len(candidates) == 1
    assert candidates[0].severity == "P1"
    assert candidates[0].result == "error"


def test_pass_produces_no_candidates():
    """pass 结果 → 无候选。"""
    spec = _make_spec()
    envelope = _make_run_envelope("pass")
    candidates = triage_failure(envelope, spec)
    assert candidates == []


def test_candidate_has_failed_in_and_caused_by_edges():
    """候选含 FAILED_IN(run) + CAUSED_BY(event/api) 边。"""
    spec = _make_spec()
    envelope = _make_run_envelope("fail")
    candidates = triage_failure(envelope, spec)

    c = candidates[0]
    predicates = [e["predicate"] for e in c.edges]

    # FAILED_IN(defect -> run)
    assert "FAILED_IN" in predicates
    failed_in = next(e for e in c.edges if e["predicate"] == "FAILED_IN")
    assert failed_in["from"] == c.defect_id
    assert failed_in["to"] == "RUN-ORDER-T20260520-001"

    # CAUSED_BY(defect -> event/api)
    assert "CAUSED_BY" in predicates
    caused_by = [e for e in c.edges if e["predicate"] == "CAUSED_BY"]
    targets = {e["to"] for e in caused_by}
    # COVERS 边指向 API 和 EVENT
    assert "API-ORDER-APPROVE" in targets or "EV-ORDER-APPROVE" in targets


def test_candidate_node_is_defect_type():
    """候选的 node 是 defect 类型。"""
    spec = _make_spec()
    envelope = _make_run_envelope("fail")
    candidates = triage_failure(envelope, spec)

    node = candidates[0].node
    assert node["type"] == "defect"
    assert "severity" in node["props"]
    assert node["tags"] == ["auto-triaged", "needs-review"]


def test_does_not_write_to_spec():
    """triage 不自动入库（只产出候选）。"""
    spec = _make_spec()
    envelope = _make_run_envelope("fail")
    candidates = triage_failure(envelope, spec)

    # spec 不应被修改
    original_node_count = len(spec.nodes)
    assert len(spec.nodes) == original_node_count
    # 候选的 node/edges 不在 spec 里
    for c in candidates:
        assert c.node["id"] not in {n.id for n in spec.nodes}


def test_deterministic_same_input_same_output():
    """确定性：同输入同输出。"""
    spec = _make_spec()
    envelope = _make_run_envelope("fail")
    c1 = triage_failure(envelope, spec)
    c2 = triage_failure(envelope, spec)

    assert len(c1) == len(c2)
    for a, b in zip(c1, c2):
        assert a.defect_id == b.defect_id
        assert a.severity == b.severity
        assert a.caused_by == b.caused_by


def test_render_triage_report_markdown():
    """render_triage_report 输出 Markdown。"""
    spec = _make_spec()
    envelope = _make_run_envelope("fail")
    candidates = triage_failure(envelope, spec)

    report = render_triage_report(candidates)
    assert "# 缺陷归因报告" in report
    assert "DEF-ORDER" in report
    assert "需人工确认" in report

    # 空候选
    empty_report = render_triage_report([])
    assert "无失败用例" in empty_report


def test_multiple_failed_cases():
    """多个失败用例 → 多个候选。"""
    spec = _make_spec()
    # 加第二个 case
    spec.nodes.append(Item(data={
        "id": "CASE-ORDER-CANCEL-MAIN",
        "type": "case",
        "domain": "order",
        "props": {"priority": "P1"},
    }, path="spec/nodes/order.yaml"))
    spec.edges.append(Item(data={
        "id": "edge-3",
        "from": "CASE-ORDER-CANCEL-MAIN",
        "to": "EV-ORDER-APPROVE",
        "predicate": "COVERS",
    }, path="spec/edges/order.yaml"))

    envelope = {
        "run_id": "RUN-ORDER-T001",
        "result": "fail",
        "oracles": [
            {"result": "fail", "trace": ["CASE-ORDER-APPROVE-MAIN"]},
            {"result": "fail", "trace": ["CASE-ORDER-CANCEL-MAIN"]},
            {"result": "pass", "trace": ["CASE-OTHER-OK"]},
        ],
    }
    candidates = triage_failure(envelope, spec)
    assert len(candidates) == 2
    ids = {c.case_id for c in candidates}
    assert "CASE-ORDER-APPROVE-MAIN" in ids
    assert "CASE-ORDER-CANCEL-MAIN" in ids


def test_cli_triage_from_file(tmp_path):
    """kb triage --run-file 从 JSON 文件读取并归因。"""
    import subprocess, sys

    # 写 run envelope 到临时文件
    run_file = tmp_path / "run.json"
    run_file.write_text(json.dumps(_make_run_envelope("fail")), encoding="utf-8")

    proc = subprocess.run(
        [sys.executable, "-m", "kb", "triage", "--run-file", str(run_file), "--no-timestamp"],
        capture_output=True, timeout=30, cwd=str(REPO),
    )
    stdout = proc.stdout.decode("utf-8", errors="replace")
    assert proc.returncode == 0, f"kb triage 失败: {proc.stderr.decode('utf-8', errors='replace')}"
    d = json.loads(stdout)
    assert d["command"] == "triage"
    assert d["candidate_count"] == 1
    assert d["candidates"][0]["defect_id"].startswith("DEF-")
    # 确认输出包含 node + edges（供确认入库用）
    assert "node" in d["candidates"][0]
    assert "edges" in d["candidates"][0]
    assert d["candidates"][0]["confirmed"] is False


def test_confirm_triage_writes_to_spec(tmp_path):
    """确认入库：confirmed=true 的候选写入 spec，false 的跳过。"""
    import shutil
    from kb.triage import confirm_triage

    # 准备仓库根（复制 schema + policy）
    root = tmp_path / "repo"
    (root / "schema").mkdir(parents=True)
    (root / ".kb").mkdir()
    (root / "spec" / "nodes").mkdir(parents=True)
    (root / "spec" / "edges").mkdir(parents=True)
    for f in ["node.schema.json", "edge.schema.json", "facts.schema.json", "report.schema.json", "registry.yaml"]:
        shutil.copy(REPO / "schema" / f, root / "schema" / f)
    shutil.copy(REPO / ".kb" / "policy.yaml", root / ".kb" / "policy.yaml")

    # 构造 triage JSON（1 个确认，1 个未确认）
    triage_data = {
        "candidates": [
            {
                "confirmed": True,
                "node": {
                    "id": "DEF-ORDER-APPROVE-MAIN",
                    "type": "defect",
                    "domain": "order",
                    "source": {"kind": "ticket", "refs": [{"ref_kind": "ticket", "system": "kb-run", "key": "RUN-001"}]},
                    "confidence": "medium",
                    "valid_from": "2026-05-20",
                    "valid_to": None,
                    "owner": "kb",
                    "status": "active",
                    "tags": ["auto-triaged"],
                    "external_ids": [],
                    "props": {"severity": "P2", "detected_by": "kb run", "root_cause": "test"},
                },
                "edges": [
                    {"from": "DEF-ORDER-APPROVE-MAIN", "to": "RUN-001", "predicate": "FAILED_IN",
                     "source": {"kind": "code", "refs": []}, "confidence": "high",
                     "valid_from": "2026-05-20", "valid_to": None, "status": "active"},
                ],
            },
            {
                "confirmed": False,
                "node": {"id": "DEF-ORDER-OTHER", "type": "defect", "domain": "order",
                         "source": {"kind": "ticket", "refs": []}, "confidence": "low",
                         "valid_from": "2026-05-20", "valid_to": None, "owner": "kb",
                         "status": "active", "tags": [], "external_ids": [],
                         "props": {"severity": "P3"}},
                "edges": [],
            },
        ]
    }
    triage_file = tmp_path / "triage.json"
    triage_file.write_text(json.dumps(triage_data), encoding="utf-8")

    result = confirm_triage(triage_file, root, domain="order")
    assert result.confirmed_count == 1
    assert result.skipped_count == 1
    assert result.written_nodes >= 1
    assert "DEF-ORDER-APPROVE-MAIN" in result.defect_ids

    # 验证 spec 文件已写入
    nodes_file = root / "spec" / "nodes" / "order.yaml"
    assert nodes_file.exists()
    import yaml
    data = yaml.safe_load(nodes_file.read_text(encoding="utf-8"))
    ids = [n["id"] for n in data.get("nodes", [])]
    assert "DEF-ORDER-APPROVE-MAIN" in ids
    # 未确认的不应入库
    assert "DEF-ORDER-OTHER" not in ids
