"""Oracle 编写辅助测试：从 CASE expected 生成 assert 表达式。

覆盖：
  1. 规则映射（状态/HTTP/错误码/列表非空）
  2. AST 白名单编译校验
  3. 编译失败的不过入库
  4. 自动连 ASSERTS 边
  5. 确定性
  6. CLI kb write-oracle
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kb.write_oracle import write_oracle, _map_to_expression, WRITE_ORACLE_VERSION
from kb.oracle import compile_oracle
from kb.loader import Item, SpecData

REPO = Path(__file__).resolve().parent.parent


def _make_spec(expected: list[str] | None = None) -> SpecData:
    return SpecData(
        nodes=[Item(data={
            "id": "CASE-ORDER-APPROVE-MAIN", "type": "case", "domain": "order",
            "props": {
                "priority": "P0",
                "expected": expected or ["HTTP 200", "订单状态 = APPROVED"],
            },
        }, path="spec/nodes/order.yaml")],
        edges=[], violations=[], degraded=[], files=[],
    )


def test_map_state_expression():
    """状态 = APPROVED → $.state == 'APPROVED'"""
    expr = _map_to_expression("订单状态 = APPROVED")
    assert expr == "$.state == 'APPROVED'", expr


def test_map_http_status():
    """HTTP 200 → $.status == 200"""
    expr = _map_to_expression("HTTP 200")
    assert expr == "$.status == 200", expr


def test_map_error_code():
    """返回错误码 INVALID → $.code == 'INVALID'"""
    expr = _map_to_expression("返回错误码 INVALID")
    assert expr == "$.code == 'INVALID'", expr


def test_map_list_nonempty():
    """列表非空 → len($.items) > 0"""
    expr = _map_to_expression("列表非空")
    assert expr == "len($.items) > 0", expr


def test_compiled_expressions_pass_ast():
    """生成的表达式必须过 AST 白名单编译。"""
    for text in ["状态 = APPROVED", "HTTP 200", "错误码 INVALID", "列表非空"]:
        expr = _map_to_expression(text)
        if expr:
            compile_oracle(expr)  # 不抛异常 = 通过


def test_write_oracle_generates_nodes_and_edges():
    """生成 ORAC 节点 + ASSERTS 边。"""
    spec = _make_spec(["HTTP 200", "订单状态 = APPROVED"])
    result = write_oracle(spec, "CASE-ORDER-APPROVE-MAIN")

    assert len(result.drafts) == 2
    assert all(d.compiled for d in result.drafts)
    assert len(result.nodes) == 2  # 编译通过的生成节点
    assert len(result.edges) == 2  # ASSERTS 边

    # 检查 ASSERTS 边
    for edge in result.edges:
        assert edge["predicate"] == "ASSERTS"
        assert edge["to"] == "CASE-ORDER-APPROVE-MAIN"


def test_unmappable_expected_noted():
    """无法映射的 expected → 记 note，不生成。"""
    spec = _make_spec(["一些无法映射的文本"])
    result = write_oracle(spec, "CASE-ORDER-APPROVE-MAIN")
    assert len(result.drafts) == 0
    assert any("无法映射" in n for n in result.notes)


def test_deterministic():
    """确定性：同输入同输出。"""
    spec = _make_spec(["HTTP 200", "订单状态 = APPROVED"])
    r1 = write_oracle(spec, "CASE-ORDER-APPROVE-MAIN")
    r2 = write_oracle(spec, "CASE-ORDER-APPROVE-MAIN")
    exprs1 = [d.expression for d in r1.drafts]
    exprs2 = [d.expression for d in r2.drafts]
    assert exprs1 == exprs2


def test_nonexistent_case_raises():
    """不存在的 case → ValueError。"""
    spec = _make_spec()
    with pytest.raises(ValueError, match="不存在"):
        write_oracle(spec, "CASE-NONEXISTENT-999")


def test_oracle_node_has_assert_kind():
    """生成的 ORAC 节点 kind=assert，含 fields。"""
    spec = _make_spec(["订单状态 = APPROVED"])
    result = write_oracle(spec, "CASE-ORDER-APPROVE-MAIN")
    assert len(result.nodes) == 1
    node = result.nodes[0]
    assert node["type"] == "oracle"
    assert node["props"]["kind"] == "assert"
    assert "$.state == 'APPROVED'" in node["props"]["fields"]


def test_cli_write_oracle():
    """kb write-oracle --case 输出 JSON。"""
    proc = subprocess.run(
        [sys.executable, "-m", "kb", "write-oracle", "--case", "CASE-ORDER-APPROVE-MAIN", "--no-timestamp"],
        capture_output=True, timeout=30, cwd=str(REPO),
    )
    stdout = proc.stdout.decode("utf-8", errors="replace")
    assert proc.returncode == 0, f"kb write-oracle 失败: {proc.stderr.decode('utf-8', errors='replace')}"
    d = json.loads(stdout)
    assert d["command"] == "write-oracle"
    assert d["status"] == "pass"
    assert d["draft_count"] >= 1
