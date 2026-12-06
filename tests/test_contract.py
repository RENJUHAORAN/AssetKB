"""O2 contract 判定测试：响应是否符合 OpenAPI schema。

与 O1 assert 的分工：
  - assert 判"值对不对"（业务语义，人写）
  - contract 判"结构对不对"（类型/必填/枚举，从契约生成）

核心红线与 O1 一致：**契约不可用必须是 error，不能是 fail**，
否则契约文件缺失会被误读成"产品不符合契约"。
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest
import yaml

from kb.contract import (
    ContractError,
    build_contract_from_spec_node,
    evaluate_contract,
    load_contract,
)
from kb.oracle import ERROR, FAIL, PASS

REPO = Path(__file__).resolve().parent.parent
GOLDEN = REPO / "tests" / "golden" / "openapi" / "order.openapi.json"


@pytest.fixture(scope="module")
def contract():
    return load_contract(GOLDEN)


VALID_ORDER = {"id": "o-1", "state": "PENDING", "total": 99.5, "customerId": "c-1"}


# ---------------------------------------------------------------------------
# 1. 契约加载
# ---------------------------------------------------------------------------
def test_load_contract_indexes_schemas(contract):
    assert contract.has("Order")
    assert contract.source.endswith("order.openapi.json")
    assert len(contract.schemas) >= 20


def test_load_contract_missing_file():
    with pytest.raises(ContractError):
        load_contract(REPO / "nope.openapi.json")


def test_load_contract_rejects_swagger_2(tmp_path):
    path = tmp_path / "v2.json"
    path.write_text(json.dumps({"swagger": "2.0", "paths": {}}), encoding="utf-8")
    with pytest.raises(ContractError):
        load_contract(path)


def test_refs_are_inlined(contract):
    """OrderPage.items 引用了 Order，展开后应能校验数组元素。"""
    page = {"items": [VALID_ORDER], "total": 1}
    assert contract.validate("OrderPage", page) == []


def test_nested_ref_violation_is_reported(contract):
    page = {"items": [{"id": 1}], "total": 1}
    errors = contract.validate("OrderPage", page)
    assert errors, "嵌套引用里的错误必须被报出"
    assert any("required" in e or "type" in e for e in errors)


# ---------------------------------------------------------------------------
# 2. 四态判定
# ---------------------------------------------------------------------------
def test_contract_pass(contract):
    result = evaluate_contract(
        "ORAC-ORDER-SCHEMA", contract=contract, schema_ref="Order", payload=VALID_ORDER
    )
    assert result.result == PASS
    assert "Order" in result.actual


def test_contract_fail_on_wrong_type(contract):
    payload = dict(VALID_ORDER, id=123)
    result = evaluate_contract(
        "ORAC-ORDER-SCHEMA", contract=contract, schema_ref="Order", payload=payload
    )
    assert result.result == FAIL
    assert "id" in result.actual


def test_contract_fail_on_missing_required(contract):
    payload = {"id": "o-1", "total": 1.0}  # 缺 state
    result = evaluate_contract(
        "ORAC-ORDER-SCHEMA", contract=contract, schema_ref="Order", payload=payload
    )
    assert result.result == FAIL
    assert "state" in result.actual


def test_contract_error_when_schema_missing(contract):
    """契约里没有这个 schema -> error，绝不能是 fail。"""
    result = evaluate_contract(
        "ORAC-X", contract=contract, schema_ref="NoSuchSchema", payload={}
    )
    assert result.result == ERROR
    assert "找不到 schema" in result.message


def test_contract_error_when_field_path_missing(contract):
    """fields 指向的路径不存在 -> error（契约要求校验的位置没有数据）。"""
    result = evaluate_contract(
        "ORAC-X",
        contract=contract,
        schema_ref="Order",
        payload={"data": {}},
        fields=["$.nope"],
    )
    assert result.result == ERROR


def test_contract_checks_substructure(contract):
    """fields 指定入口点：只校验 data 子结构，不受信封字段影响。"""
    envelope = {"code": 0, "message": "success", "data": VALID_ORDER}
    result = evaluate_contract(
        "ORAC-X", contract=contract, schema_ref="Order", payload=envelope, fields=["$.data"]
    )
    assert result.result == PASS, result.actual


def test_contract_substructure_fail(contract):
    envelope = {"code": 0, "data": {"id": 1}}
    result = evaluate_contract(
        "ORAC-X", contract=contract, schema_ref="Order", payload=envelope, fields=["$.data"]
    )
    assert result.result == FAIL


# ---------------------------------------------------------------------------
# 3. 三段式信息
# ---------------------------------------------------------------------------
def test_contract_failure_is_explainable(contract):
    result = evaluate_contract(
        "ORAC-ORDER-SCHEMA",
        contract=contract,
        schema_ref="Order",
        payload={"id": 1},
        message="订单响应必须符合契约",
        evidence={"endpoint": "GET /api/orders/o-1", "status": 200},
        trace=["CASE-ORDER-DETAIL", "REQ-ORDER-QUERY"],
    )
    text = result.render()
    assert "期望:" in text and "Order" in text
    assert "实际:" in text and "<root>" in text or "id" in text
    assert "证据:" in text and "GET /api/orders/o-1" in text
    assert "溯源:" in text and "REQ-ORDER-QUERY" in text


# ---------------------------------------------------------------------------
# 4. 从 spec 节点反推（自动生成 contract oracle）
# ---------------------------------------------------------------------------
def test_build_contract_from_spec_node():
    node = {"props": {"name": "Order", "origin": "openapi", "fields": []}}
    assert build_contract_from_spec_node(node) == ("Order", [])


def test_build_contract_ignores_dto_origin():
    node = {"props": {"name": "ApproveRequest", "origin": "dto"}}
    assert build_contract_from_spec_node(node) is None


# ---------------------------------------------------------------------------
# 5. 枚举与数组约束
# ---------------------------------------------------------------------------
def test_enum_like_constraint(tmp_path):
    """字段级约束（minLength/maxLength）必须生效。"""
    doc = {
        "openapi": "3.0.3",
        "info": {"title": "t", "version": "1"},
        "components": {
            "schemas": {
                "Strict": {
                    "type": "object",
                    "properties": {
                        "reason": {"type": "string", "maxLength": 5},
                        "qty": {"type": "integer", "minimum": 1},
                    },
                    "required": ["reason"],
                }
            }
        },
        "paths": {},
    }
    path = tmp_path / "s.json"
    path.write_text(json.dumps(doc), encoding="utf-8")
    cs = load_contract(path)

    ok = evaluate_contract("O", contract=cs, schema_ref="Strict", payload={"reason": "abc", "qty": 2})
    assert ok.result == PASS

    too_long = evaluate_contract(
        "O", contract=cs, schema_ref="Strict", payload={"reason": "abcdefgh"}
    )
    assert too_long.result == FAIL

    too_small = evaluate_contract(
        "O", contract=cs, schema_ref="Strict", payload={"reason": "a", "qty": 0}
    )
    assert too_small.result == FAIL
