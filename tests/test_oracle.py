"""oracle 编译器与判定器的回归测试。

核心红线：**注入必须被拒**。
如果 oracle 能"兜底通过"，后续所有指标都不可信 —— 这五条用例是地基。
"""
from __future__ import annotations

import json

import pytest

from kb.oracle import (
    E012,
    ERROR,
    FAIL,
    PASS,
    SKIP,
    OracleCompileError,
    OracleEvalError,
    compile_oracle,
    evaluate_oracle,
    render_cache_entry,
    resolve_path,
    skip_oracle,
)

PAYLOAD = {
    "state": "APPROVED",
    "total": 99.5,
    "tags": ["vip", "new"],
    "member": {"level": "GOLD", "active": True, "borrowCount": 3},
    "items": [{"sku": "A", "qty": 2}, {"sku": "B", "qty": 0}],
}


# ---------------------------------------------------------------------------
# 1. 注入必须被拒（5 条，本文件最重要的一组）
# ---------------------------------------------------------------------------
INJECTIONS = [
    ("__import__('os').system('echo hi')", "dunder/import"),
    ("open('/etc/passwd').read()", "open"),
    ("().__class__.__bases__", "dunder/属性访问"),
    ('eval("1+1")', "eval"),
    ("getattr(payload, 'state')", "getattr/未定义标识符"),
]


@pytest.mark.parametrize("expr,reason", INJECTIONS, ids=[r for _, r in INJECTIONS])
def test_injection_must_be_rejected(expr, reason):
    with pytest.raises(OracleCompileError) as info:
        compile_oracle(expr)
    assert info.value.code == E012
    assert "E012" in str(info.value)


def test_injection_via_evaluate_returns_error_not_pass():
    """注入表达式经 evaluate_oracle 必须返回 ERROR，绝不能是 PASS。"""
    for expr, _ in INJECTIONS:
        result = evaluate_oracle("ORAC-TEST-INJ", expr, PAYLOAD)
        assert result.result == ERROR, f"{expr} 竟然返回 {result.result}"
        assert result.result != PASS


# ---------------------------------------------------------------------------
# 2. 合法表达式
# ---------------------------------------------------------------------------
LEGAL = [
    ("$.state == 'APPROVED'", True),
    ("$.state != 'PENDING'", True),
    ("$.total > 90", True),
    ("$.total >= 99.5", True),
    ("$.member.level == 'GOLD'", True),
    ("$.member.active == True", True),
    ("$.member.borrowCount < 5", True),
    ("'vip' in $.tags", True),
    ("'bronze' not in $.tags", True),
    ("len($.items) == 2", True),
    ("$.items[0].sku == 'A'", True),
    ("$.items[-1].qty == 0", True),
    ("any([$.member.active, $.member.borrowCount > 1])", True),
    ("all([$.total > 0, $.member.borrowCount >= 0])", True),
    ("upper($.member.level) == 'GOLD'", True),
    ("startswith($.state, 'APP')", True),
    ("$.member.borrowCount + 1 == 4", True),
    ("not ($.state == 'REJECTED')", True),
    ("$.state == 'REJECTED'", False),
    ("len($.items) == 5", False),
]


@pytest.mark.parametrize("expr,expected", LEGAL, ids=[e for e, _ in LEGAL])
def test_legal_expression_evaluates(expr, expected):
    compiled = compile_oracle(expr)
    assert compiled.evaluate(PAYLOAD) is expected


def test_paths_are_collected_for_audit():
    compiled = compile_oracle("$.state == 'APPROVED' and $.member.level == 'GOLD'")
    assert compiled.paths == ["$.member.level", "$.state"]


# ---------------------------------------------------------------------------
# 3. 四态判定
# ---------------------------------------------------------------------------
def test_pass_state():
    result = evaluate_oracle("ORAC-1", "$.state == 'APPROVED'", PAYLOAD)
    assert result.result == PASS
    assert "$.state" in result.actual


def test_fail_state_with_three_part_message():
    result = evaluate_oracle(
        "ORAC-ORDER-APPROVE-STATE",
        "$.state == 'APPROVED'",
        {"state": "PENDING"},
        message="审批后状态必须为 APPROVED",
        evidence={"endpoint": "POST /api/orders/42/approve", "status": 200},
        trace=["CASE-ORDER-APPROVE-MAIN", "REQ-ORDER-APPROVE"],
    )
    assert result.result == FAIL
    text = result.render()
    # 三段式：期望 / 实际 / 证据 / 溯源
    assert "期望:" in text and "$.state == 'APPROVED'" in text
    assert "实际:" in text and "PENDING" in text
    assert "证据:" in text and "POST /api/orders/42/approve" in text
    assert "溯源:" in text and "REQ-ORDER-APPROVE" in text


def test_error_state_is_not_fail():
    """运行期错误必须是 error，不能算成 fail（否则污染失败率）。"""
    result = evaluate_oracle("ORAC-2", "$.missing_field == 1", {"other": 1})
    assert result.result == ERROR
    assert result.result != FAIL


def test_compile_error_is_error_not_fail():
    result = evaluate_oracle("ORAC-3", "1 +", PAYLOAD)
    assert result.result == ERROR
    assert "E012" in result.message


def test_skip_state():
    result = skip_oracle("ORAC-4", "前置状态不是 PENDING")
    assert result.result == SKIP
    assert "PENDING" in result.message


def test_results_are_four_states_only():
    from kb.oracle import RESULTS

    assert set(RESULTS) == {"pass", "fail", "error", "skip"}


# ---------------------------------------------------------------------------
# 4. JSONPath 解析
# ---------------------------------------------------------------------------
def test_jsonpath_resolution():
    assert resolve_path(PAYLOAD, ["state"]) == "APPROVED"
    assert resolve_path(PAYLOAD, ["items", 0, "sku"]) == "A"
    assert resolve_path(PAYLOAD, ["items", -1, "qty"]) == 0


def test_jsonpath_missing_field_raises():
    with pytest.raises(OracleEvalError):
        resolve_path(PAYLOAD, ["nope"])


def test_jsonpath_index_out_of_range():
    with pytest.raises(OracleEvalError):
        resolve_path(PAYLOAD, ["items", 9])


# ---------------------------------------------------------------------------
# 5. 禁止语法（白名单完整性）
# ---------------------------------------------------------------------------
FORBIDDEN = [
    "lambda x: x",
    "[x for x in $.items]",
    "{k: 1 for k in $.tags}",
    "x := 1",
    "f'{$.state}'",
    "$.state.__class__",
    "(1).real",
]


@pytest.mark.parametrize("expr", FORBIDDEN)
def test_forbidden_syntax_rejected(expr):
    with pytest.raises(OracleCompileError):
        compile_oracle(expr)


def test_non_whitelisted_function_rejected():
    with pytest.raises(OracleCompileError) as info:
        compile_oracle("sum($.tags) == 1")
    assert "非白名单函数" in str(info.value)


def test_empty_expression_rejected():
    with pytest.raises(OracleCompileError):
        compile_oracle("   ")


# ---------------------------------------------------------------------------
# 6. 编译缓存（可审计）
# ---------------------------------------------------------------------------
def test_cache_entry_is_stable_and_auditable():
    first = render_cache_entry("ORAC-ORDER-APPROVE-STATE", "$.state == 'APPROVED'")
    second = render_cache_entry("ORAC-ORDER-APPROVE-STATE", "$.state == 'APPROVED'")
    assert first == second, "同输入必须产出相同缓存（P1 确定性）"
    data = json.loads(first)
    assert data["oracle_id"] == "ORAC-ORDER-APPROVE-STATE"
    assert data["paths"] == ["$.state"]
    assert "ast" in data
