"""M2 验收：合成器规则、落盘幂等、版本递增。"""
from __future__ import annotations

from pathlib import Path

from kb.registry import Registry
from kb.synth import synthesize
from kb.write import read_back, write_spec

REPO = Path(__file__).resolve().parent.parent
REGISTRY = Registry.load(REPO / "schema" / "registry.yaml")
TODAY = "2026-05-20"


def code(symbol: str) -> dict:
    return {
        "ref_kind": "code",
        "file": f"src/{symbol}.java",
        "line": 10,
        "commit": "9f2c1ab",
        "snippet_hash": "sha256:" + "ab" * 32,
    }


def facts(*items: dict) -> dict:
    return {"schema_version": "1.0", "facts": list(items)}


def f(kind: str, seed: str, node_type: str, attrs: dict, **kw) -> dict:
    return {
        "fact_id": f"{kind}:{'0' * 12}",
        "kind": kind,
        "subject_hint": {"type": node_type, "id_seed": seed},
        "confidence": kw.pop("confidence", "high"),
        "evidence": [code(seed)],
        "attrs": attrs,
        **kw,
    }


def build(*items: dict):
    return synthesize(facts(*items), REGISTRY, domain="order", owner="order-team", today=TODAY)


def test_http_route_becomes_api_and_event():
    result = build(
        f(
            "http_route",
            "APPROVE",
            "api",
            {
                "method": "POST",
                "path": "/orders/{id}/approve",
                "framework": "openapi",
                "event_seed": "APPROVE",
                "event_title": "订单审批",
            },
        )
    )
    ids = [n["id"] for n in result.nodes]
    assert "API-ORDER-APPROVE" in ids
    assert "EV-ORDER-APPROVE" in ids
    assert "IMPLEMENTS" in [e["predicate"] for e in result.edges]


def test_ui_route_and_locator_join():
    result = build(
        f("ui_route", "LIST", "page", {"path": "/orders", "component": "OrderList.vue"}),
        f(
            "ui_locator",
            "APPROVE-BTN",
            "locator",
            {
                "semantic_name": "审批按钮",
                "selector": "[data-testid=approve]",
                "selector_kind": "testid",
                "page_route": "/orders",
            },
        ),
    )
    assert "PAGE-ORDER-LIST" in [n["id"] for n in result.nodes]
    assert any(e["predicate"] == "LOCATES" for e in result.edges), result.notes


def test_ui_call_matches_api_path():
    result = build(
        f("http_route", "APPROVE", "api", {"method": "POST", "path": "/orders/{id}/approve", "framework": "openapi"}),
        f("ui_route", "LIST", "page", {"path": "/orders", "component": "OrderList.vue"}),
        f(
            "ui_call",
            "APPROVE-CALL",
            "api",
            {
                "url": "/orders/{id}/approve",
                "method": "POST",
                "page_route": "/orders",
            },
        ),
    )
    assert any(e["predicate"] == "CALLS" for e in result.edges), (result.notes, result.edges)


def test_state_and_guard_produce_guards_edge():
    result = build(
        f(
            "http_route",
            "APPROVE",
            "api",
            {"method": "POST", "path": "/orders/{id}/approve", "framework": "openapi", "event_seed": "APPROVE"},
        ),
        f("state_enum", "STATUS", "state", {"enum": "OrderStatus", "values": ["PENDING", "APPROVED"]}),
        f(
            "guard",
            "APPROVE",
            "event",
            {"guard_kind": "state", "expression": "state == PENDING", "applies_to": "APPROVE"},
        ),
    )
    assert any(e["predicate"] == "GUARDS" for e in result.edges), (result.edges, result.notes)


def test_test_case_covers_target():
    result = build(
        f("http_route", "APPROVE", "api", {"method": "POST", "path": "/orders/{id}/approve", "framework": "openapi"}),
        f("test_case", "APPROVE-MAIN", "case", {"priority": "P0", "covers": ["APPROVE"], "title": "主流程"}),
    )
    assert any(e["predicate"] == "COVERS" for e in result.edges), result.notes


def test_auth_guard_produces_authorizes():
    result = build(
        f(
            "http_route",
            "APPROVE",
            "api",
            {
                "method": "POST",
                "path": "/orders/{id}/approve",
                "framework": "openapi",
                "event_seed": "APPROVE",
                "handler_ref": "approve",
            },
        ),
        f(
            "guard",
            "APPROVE",
            "event",
            {"guard_kind": "auth", "expression": "hasRole('FINANCE')", "applies_to": "approve", "role": "FINANCE"},
        ),
    )
    assert any(e["predicate"] == "AUTHORIZES" for e in result.edges), (result.edges, result.notes)


def test_write_is_idempotent(tmp_path):
    result = build(f("http_route", "APPROVE", "api", {"method": "POST", "path": "/x", "framework": "openapi"}))
    first = write_spec(root=tmp_path, domain="order", nodes=result.nodes, edges=result.edges, now="2026-05-20T00:00:00Z")
    before = (tmp_path / "spec" / "nodes" / "order.yaml").read_bytes()
    second = write_spec(root=tmp_path, domain="order", nodes=result.nodes, edges=result.edges, now="2026-05-21T00:00:00Z")
    after = (tmp_path / "spec" / "nodes" / "order.yaml").read_bytes()
    assert first["nodes_created"] == 1
    assert second["nodes_updated"] == 0
    assert before == after, "重跑不应改动字节（含 updated_at）"


def test_version_bumps_only_changed_node(tmp_path):
    base = [
        f("http_route", "APPROVE", "api", {"method": "POST", "path": "/x", "framework": "openapi"}),
        f("http_route", "CREATE", "api", {"method": "POST", "path": "/y", "framework": "openapi"}),
    ]
    write_spec(root=tmp_path, domain="order", nodes=build(*base).nodes, edges=[], now="2026-05-20T00:00:00Z")
    changed = [
        f("http_route", "APPROVE", "api", {"method": "PUT", "path": "/x", "framework": "openapi"}),
        base[1],
    ]
    write_spec(root=tmp_path, domain="order", nodes=build(*changed).nodes, edges=[], now="2026-05-21T00:00:00Z")
    nodes = {n.id: n.data for n in read_back(tmp_path).nodes}
    assert nodes["API-ORDER-APPROVE"]["version"] == 2
    assert nodes["API-ORDER-CREATE"]["version"] == 1


def test_pf016_invalid_api_path_rejected():
    """PF-016：含中文注释/空格的 path 不得生成节点，记 skipped。"""
    result = build(
        f(
            "http_route",
            "BAD-PATH",
            "api",
            {
                "method": "GET",
                "path": "/api/loans/分页查询图书",
                "framework": "openapi",
            },
        )
    )
    ids = [n["id"] for n in result.nodes]
    assert not any("BAD" in i for i in ids), f"脏 path 不应生成节点: {ids}"
    assert any("path 不合法" in s for s in result.skipped), f"skipped 应记录拒收原因: {result.skipped}"


def test_pf016_valid_path_still_works():
    """PF-016：合法 path 不受影响。"""
    result = build(
        f("http_route", "APPROVE", "api", {"method": "POST", "path": "/orders/{id}/approve", "framework": "openapi"})
    )
    assert "API-ORDER-APPROVE" in [n["id"] for n in result.nodes]
