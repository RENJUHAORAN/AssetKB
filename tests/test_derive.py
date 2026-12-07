"""用例推导测试：图结构驱动 11 种方法论，从 REQ-* 自动生成 CASE-*。

覆盖：
  1. 等价类划分（角色/状态条件）
  2. 边界值分析（数值范围/长度）
  3. 场景法（EV + TRIGGERS）
  4. 状态机测试（ST + transitions + GUARDS）
  5. 权限矩阵（ROLE + AUTHORIZES）
  6. 判定表（多条件组合）
  7. 异常路径（"不允许"条件）
  8. 确定性（P1）
  9. CLI kb derive
"""
from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

from kb.derive import derive_cases, DERIVE_VERSION
from kb.loader import Item, SpecData, load_spec

REPO = Path(__file__).resolve().parent.parent


def _make_spec(
    *,
    criteria: list[str] | None = None,
    events: list[dict] | None = None,
    states: list[dict] | None = None,
    roles: list[dict] | None = None,
    edges: list[dict] | None = None,
    domain: str = "order",
) -> SpecData:
    """构造测试用 spec。"""
    nodes = [
        Item(data={
            "id": "REQ-ORDER-APPROVE", "type": "requirement", "domain": domain,
            "props": {"acceptance_criteria": criteria or [
                "仅 FINANCE 角色可调用审批接口",
                "订单状态必须为 PENDING",
                "审批后状态变为 APPROVED 并通知买家",
                "不允许审批已取消的订单",
            ]},
        }, path="spec/nodes/order.yaml"),
    ]

    for ev in events or []:
        nodes.append(Item(data=ev, path="spec/nodes/order.yaml"))
    for st in states or []:
        nodes.append(Item(data=st, path="spec/nodes/order.yaml"))
    for role in roles or []:
        nodes.append(Item(data=role, path="spec/nodes/order.yaml"))

    edge_list = edges or []
    # 默认加 DERIVED_FROM(EV→REQ)
    if events:
        for ev in events:
            edge_list.append({"from": ev["id"], "to": "REQ-ORDER-APPROVE", "predicate": "DERIVED_FROM"})

    edge_items = [Item(data=e, path="spec/edges/order.yaml") for e in edge_list]
    return SpecData(nodes=nodes, edges=edge_items, violations=[], degraded=[], files=[])


def test_equivalence_class_role():
    """等价类划分：角色条件 → 有效+无效两类。"""
    spec = _make_spec()
    result = derive_cases(spec, "REQ-ORDER-APPROVE")
    eq_cases = [c for c in result.cases if c.methodology == "等价类划分"]
    # FINANCE 角色 → 有效 + 无效
    assert any("FINANCE" in c.title and "有效" in c.title for c in eq_cases)
    assert any("FINANCE" in c.title and "无效" in c.title for c in eq_cases)


def test_equivalence_class_state():
    """等价类划分：状态条件 → 有效+无效。"""
    spec = _make_spec()
    result = derive_cases(spec, "REQ-ORDER-APPROVE")
    eq_cases = [c for c in result.cases if c.methodology == "等价类划分"]
    assert any("PENDING" in c.title for c in eq_cases), [c.title for c in eq_cases]


def test_exception_path():
    """异常路径："不允许" 条件 → 异常用例。"""
    spec = _make_spec()  # 含 "不允许审批已取消的订单"
    result = derive_cases(spec, "REQ-ORDER-APPROVE")
    err_cases = [c for c in result.cases if c.methodology == "异常路径"]
    assert len(err_cases) >= 1, f"应有异常路径用例: {[c.methodology for c in result.cases]}"


def test_boundary_values():
    """边界值分析：数值范围 → min/max/over/under。"""
    spec = _make_spec(criteria=[
        "借书数量范围 1~10",
        "书名长度最多 20 字符",
    ])
    result = derive_cases(spec, "REQ-ORDER-APPROVE")
    bnd_cases = [c for c in result.cases if c.methodology == "边界值分析"]
    assert len(bnd_cases) >= 4, f"应有 ≥4 个边界值用例: {len(bnd_cases)}"


def test_scenario_single_event():
    """场景法：单事件（无 TRIGGERS 链）→ 单事件场景。"""
    spec = _make_spec(events=[{
        "id": "EV-ORDER-APPROVE", "type": "event", "domain": "order",
        "title": "订单审批",
        "props": {"trigger": "POST /orders/{id}/approve"},
    }])
    result = derive_cases(spec, "REQ-ORDER-APPROVE")
    scn_cases = [c for c in result.cases if c.methodology == "场景法"]
    assert len(scn_cases) >= 1, f"应有场景法用例: {[c.methodology for c in result.cases]}"


def test_scenario_with_triggers_chain():
    """场景法：有 TRIGGERS 链 → 基本流+备选流+异常流。"""
    spec = _make_spec(
        events=[
            {"id": "EV-ORDER-APPROVE", "type": "event", "domain": "order",
             "title": "订单审批", "props": {"trigger": "POST /approve"}},
            {"id": "EV-ORDER-NOTIFY", "type": "event", "domain": "order",
             "title": "通知买家", "props": {"trigger": "POST /notify"}},
        ],
        edges=[
            {"from": "EV-ORDER-APPROVE", "to": "EV-ORDER-NOTIFY", "predicate": "TRIGGERS"},
            {"from": "EV-ORDER-APPROVE", "to": "REQ-ORDER-APPROVE", "predicate": "DERIVED_FROM"},
        ],
    )
    result = derive_cases(spec, "REQ-ORDER-APPROVE")
    scn_cases = [c for c in result.cases if c.methodology == "场景法"]
    # 有 TRIGGERS 链 → 应有基本流+备选流+异常流
    assert any("基本流" in c.title for c in scn_cases), [c.title for c in scn_cases]


def test_state_machine():
    """状态机测试：ST + transitions → 有效/无效迁移。"""
    spec = _make_spec(states=[{
        "id": "ST-ORDER-ORDERSTATUS", "type": "state", "domain": "order",
        "props": {
            "machine": "OrderStatus",
            "transitions": [
                {"from": "PENDING", "to": "APPROVED"},
                {"from": "APPROVED", "to": "SHIPPED"},
            ],
        },
    }])
    result = derive_cases(spec, "REQ-ORDER-APPROVE")
    st_cases = [c for c in result.cases if c.methodology == "状态机测试"]
    assert len(st_cases) >= 2, f"应有 ≥2 个状态机用例: {len(st_cases)}"
    assert any("有效迁移" in c.title for c in st_cases)
    assert any("无效迁移" in c.title for c in st_cases)


def test_permission_matrix():
    """权限矩阵：ROLE + AUTHORIZES → 允许+拒绝。"""
    spec = _make_spec(
        events=[{"id": "EV-ORDER-APPROVE", "type": "event", "domain": "order",
                 "title": "订单审批", "props": {"trigger": "POST /approve"}}],
        roles=[{"id": "ROLE-ORDER-FINANCE", "type": "role", "domain": "order",
                "props": {"authz_model": "rbac"}}],
        edges=[
            {"from": "ROLE-ORDER-FINANCE", "to": "EV-ORDER-APPROVE", "predicate": "AUTHORIZES"},
            {"from": "EV-ORDER-APPROVE", "to": "REQ-ORDER-APPROVE", "predicate": "DERIVED_FROM"},
        ],
    )
    result = derive_cases(spec, "REQ-ORDER-APPROVE")
    auth_cases = [c for c in result.cases if c.methodology == "权限矩阵"]
    assert len(auth_cases) >= 1, f"应有权限矩阵用例: {[c.methodology for c in result.cases]}"
    assert any("允许" in c.title for c in auth_cases)


def test_decision_table():
    """判定表：≥2 个"必须"条件 → 全组合覆盖。"""
    spec = _make_spec(criteria=[
        "订单状态必须为 PENDING",
        "操作人必须为 FINANCE 角色",
    ])
    result = derive_cases(spec, "REQ-ORDER-APPROVE")
    dec_cases = [c for c in result.cases if c.methodology == "判定表"]
    # 2 条件 → 4 组合
    assert len(dec_cases) == 4, f"2 条件应生成 4 组合: {len(dec_cases)}"


def test_deterministic():
    """确定性：同输入同输出。"""
    spec = _make_spec()
    r1 = derive_cases(spec, "REQ-ORDER-APPROVE")
    r2 = derive_cases(spec, "REQ-ORDER-APPROVE")
    ids1 = [c.case_id for c in r1.cases]
    ids2 = [c.case_id for c in r2.cases]
    assert ids1 == ids2, "同输入 case_id 必须一致"


def test_covers_and_derived_from_edges():
    """生成的边含 COVERS + DERIVED_FROM。"""
    spec = _make_spec()
    result = derive_cases(spec, "REQ-ORDER-APPROVE")
    predicates = {e["predicate"] for e in result.edges}
    assert "COVERS" in predicates
    assert "DERIVED_FROM" in predicates
    # 每个 CASE 应有 COVERS + DERIVED_FROM
    for case in result.cases:
        has_covers = any(e["from"] == case.case_id and e["predicate"] == "COVERS" for e in result.edges)
        has_derived = any(e["from"] == case.case_id and e["predicate"] == "DERIVED_FROM" for e in result.edges)
        assert has_covers, f"{case.case_id} 缺 COVERS 边"
        assert has_derived, f"{case.case_id} 缺 DERIVED_FROM 边"


def test_nonexistent_req_raises():
    """不存在的 REQ → ValueError。"""
    spec = _make_spec()
    with pytest.raises(ValueError, match="不存在"):
        derive_cases(spec, "REQ-NONEXISTENT-999")


def test_fallback_main_case():
    """无信号 → 兜底主流程用例。"""
    spec = _make_spec(criteria=["系统应当正常运行"])
    result = derive_cases(spec, "REQ-ORDER-APPROVE")
    assert len(result.cases) >= 1, "至少应有兜底用例"


def test_cli_derive():
    """kb derive --from REQ-* 输出 JSON。"""
    proc = subprocess.run(
        [sys.executable, "-m", "kb", "derive", "--from", "REQ-ORDER-APPROVE", "--no-timestamp"],
        capture_output=True, timeout=30, cwd=str(REPO),
    )
    stdout = proc.stdout.decode("utf-8", errors="replace")
    assert proc.returncode == 0, f"kb derive 失败: {proc.stderr.decode('utf-8', errors='replace')}"
    d = json.loads(stdout)
    assert d["command"] == "derive"
    assert d["status"] == "pass"
    assert d["case_count"] >= 1
    assert len(d["methodologies"]) >= 1
