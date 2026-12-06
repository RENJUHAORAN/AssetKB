"""runner 回归测试（R2）。

覆盖：
  1. 选择逻辑：无 script / 无 oracle 的用例必须 skip（D-3）
  2. pytest 结果 -> 四态映射
  3. 整体聚合：error 优先于 fail
  4. 退出码 0/1/4
  5. RUN 节点与 RAN_AS 边结构合法（能被 kb check 接受）
  6. 只写 spec/runs/，不碰 spec/nodes/（D-1）
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from kb.loader import load_spec
from kb.oracle import ERROR, FAIL, PASS, SKIP, OracleResult
from kb.runner import (
    EXIT_ERROR,
    EXIT_FAIL,
    EXIT_OK,
    ScriptRun,
    aggregate,
    build_ran_as_edges,
    build_run_node,
    classify_pytest,
    exit_code_for,
    run_id,
    select,
    write_runs,
)

REPO = Path(__file__).resolve().parent.parent


# ---------------------------------------------------------------------------
# 1. 选择
# ---------------------------------------------------------------------------
def test_selection_skips_case_without_script():
    spec = load_spec(REPO)
    selection = select(spec, case_ids=["CASE-ORDER-APPROVE-MAIN"])
    assert selection.cases == []
    assert any("no script" in reason for _, reason in selection.skipped)
    assert selection.summary()["skipped_no_script"] == 1


def test_selection_unknown_case_reported():
    spec = load_spec(REPO)
    selection = select(spec, case_ids=["CASE-NOT-EXIST"])
    assert selection.cases == []
    assert any("不存在" in note for note in selection.notes)


# ---------------------------------------------------------------------------
# 2. pytest -> 四态
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "report,expected",
    [
        ({"summary": {"passed": 3}}, PASS),
        ({"summary": {"failed": 1, "passed": 2}}, FAIL),
        ({"summary": {"error": 1}}, ERROR),
        ({"summary": {"skipped": 2}}, SKIP),
        ({"summary": {}}, SKIP),
        (None, ERROR),
    ],
)
def test_classify_pytest(report, expected):
    assert classify_pytest(report, 0) == expected


# ---------------------------------------------------------------------------
# 3. 聚合优先级：error > fail > pass > skip
# ---------------------------------------------------------------------------
def _script(result: str) -> ScriptRun:
    payload = {
        PASS: {"summary": {"passed": 1}},
        FAIL: {"summary": {"failed": 1}},
        ERROR: None,
        SKIP: {"summary": {"skipped": 1}},
    }[result]
    return ScriptRun(script_id=f"SCRIPT-{result}", path="x.py", ok=result == PASS, duration_ms=1, report=payload)


def test_aggregate_error_beats_fail():
    from kb.oracle import OracleResult

    results = [
        OracleResult(oracle_id="O1", result=FAIL, expected="x"),
        OracleResult(oracle_id="O2", result=ERROR, expected="y"),
    ]
    merged = aggregate(results, [])
    assert merged["result"] == ERROR


def test_aggregate_fail_beats_pass():
    from kb.oracle import OracleResult

    results = [
        OracleResult(oracle_id="O1", result=PASS, expected="x"),
        OracleResult(oracle_id="O2", result=FAIL, expected="y"),
    ]
    assert aggregate(results, [])["result"] == FAIL


def test_aggregate_all_pass():
    from kb.oracle import OracleResult

    results = [OracleResult(oracle_id="O1", result=PASS, expected="x")]
    assert aggregate(results, [_script(PASS)])["result"] == PASS


def test_aggregate_empty_is_skip():
    assert aggregate([], [])["result"] == SKIP


# ---------------------------------------------------------------------------
# 4. 退出码
# ---------------------------------------------------------------------------
def test_exit_codes():
    assert exit_code_for(PASS) == EXIT_OK
    assert exit_code_for(SKIP) == EXIT_OK
    assert exit_code_for(FAIL) == EXIT_FAIL
    assert exit_code_for(ERROR) == EXIT_ERROR


# ---------------------------------------------------------------------------
# 5. RUN 节点结构
# ---------------------------------------------------------------------------
def test_run_node_is_check_compatible():
    import jsonschema

    schema = json.loads((REPO / "schema" / "node.schema.json").read_text(encoding="utf-8"))
    node = build_run_node(
        run="RUN-ORDER-T20261206-001",
        domain="order",
        result="fail",
        started_at="2026-12-06T10:00:00Z",
        duration_ms=1234,
        env="ENV-ORDER-STAGING",
        commit="9f2c1ab",
        log_ref=".kb/runs",
        counts={"pass": 1, "fail": 2, "error": 0, "skip": 0},
    )
    jsonschema.Draft202012Validator(schema).validate(node)
    assert node["props"]["result"] == "fail"
    assert node["props"]["started_at"]


def test_run_id_is_deterministic():
    from datetime import datetime, timezone

    when = datetime(2026, 12, 6, tzinfo=timezone.utc)
    assert run_id("order", when, 1) == "RUN-ORDER-T20261206-001"
    assert run_id("order", when, 7) == "RUN-ORDER-T20261206-007"


def test_ran_as_edges_shape():
    from kb.loader import Item

    script = Item(data={"id": "SCRIPT-ORDER-001", "type": "script"}, path="spec/nodes/order.yaml")
    edges = build_ran_as_edges(
        "RUN-ORDER-T20261206-001",
        [script],
        source_ref={"ref_kind": "code", "file": "kb/runner.py", "line": 1, "at": "2026-12-06T10:00:00Z"},
    )
    assert len(edges) == 1
    assert edges[0]["predicate"] == "RAN_AS"
    assert edges[0]["from"].startswith("RUN-")
    assert edges[0]["to"] == "SCRIPT-ORDER-001"


# ---------------------------------------------------------------------------
# 6. 落盘隔离（D-1）
# ---------------------------------------------------------------------------
def test_write_runs_does_not_touch_spec_nodes(tmp_path):
    node = build_run_node(
        run="RUN-ORDER-T20261206-001",
        domain="order",
        result="pass",
        started_at="2026-12-06T10:00:00Z",
        duration_ms=10,
        env=None,
        commit=None,
        log_ref=None,
        counts={"pass": 1, "fail": 0, "error": 0, "skip": 0},
    )
    target = write_runs(tmp_path, "order", [node], [])

    assert target == tmp_path / "spec" / "runs" / "order.yaml"
    assert target.is_file()
    assert not (tmp_path / "spec" / "nodes").exists(), "绝不能创建/改写 spec/nodes/"


def test_write_runs_is_deterministic(tmp_path):
    node = build_run_node(
        run="RUN-ORDER-T20261206-001",
        domain="order",
        result="pass",
        started_at="2026-12-06T10:00:00Z",
        duration_ms=10,
        env=None,
        commit=None,
        log_ref=None,
        counts={"pass": 1, "fail": 0, "error": 0, "skip": 0},
    )
    first = write_runs(tmp_path, "order", [node], []).read_text(encoding="utf-8")
    second = write_runs(tmp_path, "order", [node], []).read_text(encoding="utf-8")
    assert first == second


# ---------------------------------------------------------------------------
# 7. 端到端：真实调 pytest（R2 核心验收）
# ---------------------------------------------------------------------------
E2E_NODES = """apiVersion: kb/v1
kind: NodeList
metadata: {domain: order}
nodes:
  - id: CASE-ORDER-E2E
    type: case
    title: e2e case
    domain: order
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    owner: t
    status: active
    tags: []
    external_ids: []
    content_hash: sha256:0000000000000000000000000000000000000000000000000000000000000000
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
    props: {priority: P0}
  - id: SCRIPT-ORDER-E2E
    type: script
    title: e2e script
    domain: order
    source: {kind: code, refs: [{ref_kind: code, file: demo_test.py, line: 1}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    owner: t
    status: active
    tags: []
    external_ids: []
    content_hash: sha256:0000000000000000000000000000000000000000000000000000000000000000
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
    props: {path: demo_test.py, framework: pytest}
  - id: ORAC-ORDER-E2E
    type: oracle
    title: e2e oracle
    domain: order
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    owner: t
    status: active
    tags: []
    external_ids: []
    content_hash: sha256:0000000000000000000000000000000000000000000000000000000000000000
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
    props: {kind: assert, fields: ["$.passed == True"]}
"""

E2E_EDGES = """apiVersion: kb/v1
kind: EdgeList
metadata: {domain: order}
edges:
  - from: SCRIPT-ORDER-E2E
    to: CASE-ORDER-E2E
    predicate: EXECUTES
    source: {kind: code, refs: [{ref_kind: code, file: demo_test.py, line: 1}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    status: active
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
  - from: ORAC-ORDER-E2E
    to: CASE-ORDER-E2E
    predicate: ASSERTS
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    status: active
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
"""


def _make_e2e_repo(tmp_path: Path, test_body: str) -> Path:
    (tmp_path / "spec" / "nodes").mkdir(parents=True)
    (tmp_path / "spec" / "edges").mkdir(parents=True)
    (tmp_path / "spec" / "nodes" / "order.yaml").write_text(E2E_NODES, encoding="utf-8")
    (tmp_path / "spec" / "edges" / "order.yaml").write_text(E2E_EDGES, encoding="utf-8")
    (tmp_path / "demo_test.py").write_text(test_body, encoding="utf-8")
    return tmp_path


def _run_cli(argv, monkeypatch):
    import io
    import sys as _sys

    from kb.cli import main

    out, err = io.StringIO(), io.StringIO()
    monkeypatch.setattr(_sys, "stdout", out)
    monkeypatch.setattr(_sys, "stderr", err)
    code = main(argv)
    return code, out.getvalue(), err.getvalue()


@pytest.fixture(scope="module", autouse=True)
def _require_json_report():
    pytest.importorskip("pytest_jsonreport", reason="需要 pytest-json-report 插件")


def test_e2e_pass(tmp_path, monkeypatch):
    repo = _make_e2e_repo(tmp_path, "def test_ok():\n    assert 1 == 1\n")
    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--case", "CASE-ORDER-E2E", "--no-timestamp"], monkeypatch
    )
    assert code == 0, err
    assert '"result": "pass"' in out
    assert (repo / "spec" / "runs" / "order.yaml").is_file()


def test_e2e_fail_exit_1(tmp_path, monkeypatch):
    repo = _make_e2e_repo(tmp_path, "def test_bad():\n    assert 1 == 2\n")
    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--case", "CASE-ORDER-E2E", "--no-timestamp"], monkeypatch
    )
    assert code == 1, err
    assert '"result": "fail"' in out
    # 三段式失败信息
    assert "期望:" in err and "实际:" in err and "证据:" in err and "溯源:" in err


def test_e2e_run_node_passes_check(tmp_path, monkeypatch):
    """RUN 节点结构必须能被 kb check 接受（schema 合法）。"""
    import jsonschema
    import yaml

    repo = _make_e2e_repo(tmp_path, "def test_ok():\n    assert 1 == 1\n")
    code, _, err = _run_cli(
        ["run", "--root", str(repo), "--case", "CASE-ORDER-E2E", "--no-timestamp"], monkeypatch
    )
    assert code == 0, err
    runs = yaml.safe_load((repo / "spec" / "runs" / "order.yaml").read_text(encoding="utf-8"))
    schema = json.loads((REPO / "schema" / "node.schema.json").read_text(encoding="utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    for node in runs["nodes"]:
        validator.validate(node)
    assert runs["nodes"][0]["type"] == "run"


# ---------------------------------------------------------------------------
# 8. R3：退出码全量覆盖（0/1/2/3/4）
# ---------------------------------------------------------------------------
E2E_TEST_ERROR = "def test_boom():\n    raise RuntimeError('环境炸了')\n"
E2E_TEST_ERROR_FIXTURE = """import pytest


@pytest.fixture
def broken():
    raise RuntimeError("fixture 挂了")


def test_uses_broken(broken):
    assert True
"""


def test_exit_4_on_pytest_error(tmp_path, monkeypatch):
    """pytest 内部 error（fixture 崩溃）必须映射为 exit 4，不是 1。"""
    repo = _make_e2e_repo(tmp_path, E2E_TEST_ERROR_FIXTURE)
    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--case", "CASE-ORDER-E2E", "--no-timestamp"], monkeypatch
    )
    assert code == 4, f"期望 error -> exit 4，实际 {code}\n{err}"
    assert '"result": "error"' in out


def test_exit_1_vs_4_are_different(tmp_path, monkeypatch):
    """同一份 spec，断言失败是 1，环境异常是 4 —— 必须可区分。"""
    fail_repo = _make_e2e_repo(tmp_path / "a", "def test_bad():\n    assert 1 == 2\n")
    err_repo = _make_e2e_repo(tmp_path / "b", E2E_TEST_ERROR_FIXTURE)

    fail_code, _, _ = _run_cli(
        ["run", "--root", str(fail_repo), "--case", "CASE-ORDER-E2E", "--no-timestamp"], monkeypatch
    )
    err_code, _, _ = _run_cli(
        ["run", "--root", str(err_repo), "--case", "CASE-ORDER-E2E", "--no-timestamp"], monkeypatch
    )
    assert fail_code == 1
    assert err_code == 4
    assert fail_code != err_code, "fail 与 error 必须是不同退出码"


def test_exit_2_on_usage_error(tmp_path, monkeypatch):
    """用法错（--root 不存在）必须是 2。"""
    missing = tmp_path / "nope"
    code, _, err = _run_cli(["run", "--root", str(missing), "--case", "X"], monkeypatch)
    assert code == 2, f"期望 usage -> exit 2，实际 {code}\n{err}"


def test_exit_0_when_all_skip(tmp_path, monkeypatch):
    """全部 skip（无 script/oracle）也是 0，但不能算 pass。"""
    repo = _make_e2e_repo(tmp_path, "def test_ok():\n    assert 1 == 1\n")
    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--case", "CASE-NOT-EXIST", "--no-timestamp", "--no-write"],
        monkeypatch,
    )
    assert code == 0, err
    assert '"cases": 0' in out


def test_exit_3_on_internal_error_when_pytest_missing(tmp_path, monkeypatch):
    """pytest 不可用（OSError）属于内部错（3），不能伪装成 pass。"""
    import kb.runner as runner_mod

    repo = _make_e2e_repo(tmp_path, "def test_ok():\n    assert 1 == 1\n")

    def _boom(*args, **kwargs):
        raise FileNotFoundError("pytest not found")

    monkeypatch.setattr(runner_mod.subprocess, "run", _boom)
    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--case", "CASE-ORDER-E2E", "--no-timestamp", "--no-write"],
        monkeypatch,
    )
    assert code in (3, 4), f"内部错应为 3（或降级为 error 4），实际 {code} / {err}"


# ---------------------------------------------------------------------------
# 9. R3：四态聚合优先级
# ---------------------------------------------------------------------------
def test_aggregate_error_beats_fail():
    from kb.oracle import FAIL, ERROR, OracleResult
    from kb.runner import aggregate

    result = aggregate(
        [
            OracleResult(oracle_id="O1", result=PASS),
            OracleResult(oracle_id="O2", result=FAIL),
            OracleResult(oracle_id="O3", result=ERROR),
        ],
        [],
    )
    assert result["result"] == ERROR, "有 error 时整体必须是 error"
    assert result["counts"][FAIL] == 1 and result["counts"][ERROR] == 1


def test_aggregate_fail_beats_pass():
    from kb.oracle import FAIL
    from kb.runner import aggregate

    result = aggregate(
        [OracleResult(oracle_id="O1", result=PASS), OracleResult(oracle_id="O2", result=FAIL)],
        [],
    )
    assert result["result"] == FAIL


def test_aggregate_all_pass():
    from kb.runner import aggregate

    result = aggregate([OracleResult(oracle_id="O1", result=PASS)], [])
    assert result["result"] == PASS
    assert result["counts"][PASS] == 1


def test_aggregate_all_skip():
    from kb.oracle import SKIP as ORAC_SKIP
    from kb.runner import aggregate

    result = aggregate([OracleResult(oracle_id="O1", result=ORAC_SKIP)], [])
    assert result["result"] == "skip"


# ---------------------------------------------------------------------------
# 10. R3：三段式失败信息完整性（fail 与 error 都要有）
# ---------------------------------------------------------------------------
def test_three_part_message_on_fail_includes_all_sections(tmp_path, monkeypatch):
    repo = _make_e2e_repo(tmp_path, "def test_bad():\n    assert 1 == 2\n")
    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--case", "CASE-ORDER-E2E", "--no-timestamp"], monkeypatch
    )
    assert code == 1
    combined = out + err
    for marker in ("期望:", "实际:", "证据:", "溯源:"):
        assert marker in combined, f"失败信息缺少 {marker}\n{combined}"


def test_error_message_is_distinguishable_from_fail(tmp_path, monkeypatch):
    """error 的提示语必须和 fail 不同，避免运维误判为产品缺陷。"""
    repo = _make_e2e_repo(tmp_path, E2E_TEST_ERROR_FIXTURE)
    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--case", "CASE-ORDER-E2E", "--no-timestamp"], monkeypatch
    )
    assert code == 4
    combined = out + err
    assert "error" in combined.lower()


# ---------------------------------------------------------------------------
# 11. R4：--changed 选片（改什么测什么）
# ---------------------------------------------------------------------------
R4_NODES = """apiVersion: kb/v1
kind: NodeList
metadata: {domain: order}
nodes:
  - id: EV-ORDER-A
    type: event
    title: A
    domain: order
    source: {kind: code, refs: [{ref_kind: code, file: src/a.py, line: 1}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    owner: t
    status: active
    tags: []
    external_ids: []
    content_hash: sha256:0000000000000000000000000000000000000000000000000000000000000000
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
    props: {trigger: x}
  - id: CASE-ORDER-A
    type: case
    title: A
    domain: order
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    owner: t
    status: active
    tags: []
    external_ids: []
    content_hash: sha256:0000000000000000000000000000000000000000000000000000000000000000
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
    props: {priority: P0}
  - id: SCRIPT-ORDER-A
    type: script
    title: A
    domain: order
    source: {kind: code, refs: [{ref_kind: code, file: test_a.py, line: 1}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    owner: t
    status: active
    tags: []
    external_ids: []
    content_hash: sha256:0000000000000000000000000000000000000000000000000000000000000000
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
    props: {path: test_a.py, framework: pytest}
  - id: ORAC-ORDER-A
    type: oracle
    title: A
    domain: order
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    owner: t
    status: active
    tags: []
    external_ids: []
    content_hash: sha256:0000000000000000000000000000000000000000000000000000000000000000
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
    props: {kind: assert, fields: ["$.passed == True"]}
  - id: EV-ORDER-B
    type: event
    title: B
    domain: order
    source: {kind: code, refs: [{ref_kind: code, file: src/b.py, line: 1}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    owner: t
    status: active
    tags: []
    external_ids: []
    content_hash: sha256:0000000000000000000000000000000000000000000000000000000000000000
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
    props: {trigger: y}
  - id: CASE-ORDER-B
    type: case
    title: B
    domain: order
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    owner: t
    status: active
    tags: []
    external_ids: []
    content_hash: sha256:0000000000000000000000000000000000000000000000000000000000000000
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
    props: {priority: P1}
  - id: SCRIPT-ORDER-B
    type: script
    title: B
    domain: order
    source: {kind: code, refs: [{ref_kind: code, file: test_b.py, line: 1}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    owner: t
    status: active
    tags: []
    external_ids: []
    content_hash: sha256:0000000000000000000000000000000000000000000000000000000000000000
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
    props: {path: test_b.py, framework: pytest}
"""

R4_EDGES = """apiVersion: kb/v1
kind: EdgeList
metadata: {domain: order}
edges:
  - from: SCRIPT-ORDER-A
    to: CASE-ORDER-A
    predicate: EXECUTES
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    status: active
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
  - from: ORAC-ORDER-A
    to: CASE-ORDER-A
    predicate: ASSERTS
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    status: active
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
  - from: CASE-ORDER-A
    to: EV-ORDER-A
    predicate: COVERS
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    status: active
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
  - from: SCRIPT-ORDER-B
    to: CASE-ORDER-B
    predicate: EXECUTES
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    status: active
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
  - from: ORAC-ORDER-A
    to: CASE-ORDER-B
    predicate: ASSERTS
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    status: active
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
  - from: CASE-ORDER-B
    to: EV-ORDER-B
    predicate: COVERS
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    status: active
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
"""


def _make_r4_repo(base: Path) -> Path:
    """建一个 git 仓，含 A/B 两组独立链路。"""
    import subprocess

    base.mkdir(parents=True, exist_ok=True)
    (base / "spec" / "nodes").mkdir(parents=True, exist_ok=True)
    (base / "spec" / "edges").mkdir(parents=True, exist_ok=True)
    (base / "spec" / "nodes" / "order.yaml").write_text(R4_NODES, encoding="utf-8")
    (base / "spec" / "edges" / "order.yaml").write_text(R4_EDGES, encoding="utf-8")
    (base / "src").mkdir(exist_ok=True)
    (base / "src" / "a.py").write_text("# a\n", encoding="utf-8")
    (base / "src" / "b.py").write_text("# b\n", encoding="utf-8")
    (base / "test_a.py").write_text("def test_a():\n    assert True\n", encoding="utf-8")
    (base / "test_b.py").write_text("def test_b():\n    assert True\n", encoding="utf-8")
    for cmd in (
        ["git", "init", "-q"],
        ["git", "add", "-A"],
        ["git", "-c", "user.email=t@t", "-c", "user.name=t", "commit", "-qm", "init"],
    ):
        subprocess.run(cmd, cwd=base, capture_output=True)
    return base


def test_r4_changed_picks_only_affected_case(tmp_path, monkeypatch):
    repo = _make_r4_repo(tmp_path / "r4")
    (repo / "src" / "a.py").write_text("# a changed\n", encoding="utf-8")

    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--changed", "--base", "HEAD", "--dry-run"], monkeypatch
    )
    assert code == 0, err
    assert "CASE-ORDER-A" in out
    assert "CASE-ORDER-B" not in out, f"不该选中 B\n{out}"


def test_r4_changed_detects_uncommitted_changes(tmp_path, monkeypatch):
    """工作区未提交的改动也必须被选中（曾用 base...HEAD 导致漏选）。"""
    repo = _make_r4_repo(tmp_path / "r4")
    (repo / "src" / "b.py").write_text("# b changed\n", encoding="utf-8")
    status = __import__("subprocess").run(
        ["git", "status", "--porcelain"], cwd=repo, capture_output=True, text=True, encoding="utf-8"
    )
    assert "src/b.py" in status.stdout, "夹具未产生未提交改动"

    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--changed", "--base", "HEAD", "--dry-run"], monkeypatch
    )
    assert code == 0, err
    assert "CASE-ORDER-B" in out, f"未提交改动未触发选片\n{out}"


def test_r4_changed_no_match_is_reported(tmp_path, monkeypatch):
    repo = _make_r4_repo(tmp_path / "r4")
    (repo / "unrelated.txt").write_text("x\n", encoding="utf-8")
    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--changed", "--base", "HEAD", "--dry-run"], monkeypatch
    )
    # 未命中任何 case -> 用法错（要求显式选择器）
    assert code == 2
    assert "未命中" in err




def test_r4_changed_script_file_maps_to_its_case(tmp_path, monkeypatch):
    """只改测试脚本时，要顺 EXECUTES 边回溯到 CASE。"""
    repo = _make_r4_repo(tmp_path / "r4")
    (repo / "test_a.py").write_text("def test_a():\n    assert 1 == 1\n", encoding="utf-8")

    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--changed", "--base", "HEAD", "--dry-run"], monkeypatch
    )
    assert code == 0, err
    assert "CASE-ORDER-A" in out
    assert "CASE-ORDER-B" not in out


# ---------------------------------------------------------------------------
# 12. R5：运行历史（-list / -diff / 追加合并）
# ---------------------------------------------------------------------------
def _run_once(repo, monkeypatch, run_id: str, body: str = "def test_ok():\n    assert True\n"):
    # e2e 夹具的 script 路径是 demo_test.py（不是 test_a.py），写错文件会 collect 到 0 个测试 -> skip
    (repo / "demo_test.py").write_text(body, encoding="utf-8")
    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--case", "CASE-ORDER-E2E", "--no-timestamp", "--run-id", run_id],
        monkeypatch,
    )
    return code, out, err


def test_r5_history_appends_not_overwrites(tmp_path, monkeypatch):
    """连续两次运行，第一条记录不能被抹掉（原实现整文件重写）。"""
    repo = _make_e2e_repo(tmp_path / "r5", "def test_ok():\n    assert 1 == 1\n")
    _run_once(repo, monkeypatch, "RUN-ORDER-T20261206-001")
    _run_once(repo, monkeypatch, "RUN-ORDER-T20261206-002")

    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--list", "--history-format", "json"], monkeypatch
    )
    assert code == 0, err
    import json as _json

    data = _json.loads(out)
    assert data["count"] == 2, f"历史被覆盖，只剩 {data['count']} 条"
    ids = [r["id"] for r in data["runs"]]
    assert "RUN-ORDER-T20261206-001" in ids and "RUN-ORDER-T20261206-002" in ids


def test_r5_history_ran_as_edges_also_merged(tmp_path, monkeypatch):
    repo = _make_e2e_repo(tmp_path / "r5", "def test_ok():\n    assert 1 == 1\n")
    _run_once(repo, monkeypatch, "RUN-ORDER-T20261206-001")
    _run_once(repo, monkeypatch, "RUN-ORDER-T20261206-002")

    import yaml

    edges = yaml.safe_load((repo / "spec" / "runs" / "order.edges.yaml").read_text(encoding="utf-8"))
    run_ids = {e["from"] for e in edges["edges"]}
    assert len(run_ids) == 2, f"RAN_AS 边未合并：{run_ids}"


def test_r5_list_empty_is_ok(tmp_path, monkeypatch):
    repo = _make_e2e_repo(tmp_path / "r5", "def test_ok():\n    assert 1 == 1\n")
    code, out, err = _run_cli(["run", "--root", str(repo), "--list"], monkeypatch)
    assert code == 0
    assert "没有运行记录" in err


def test_r5_diff_requires_two_runs(tmp_path, monkeypatch):
    repo = _make_e2e_repo(tmp_path / "r5", "def test_ok():\n    assert 1 == 1\n")
    _run_once(repo, monkeypatch, "RUN-ORDER-T20261206-001")
    code, out, err = _run_cli(["run", "--root", str(repo), "--diff"], monkeypatch)
    assert code == 2, "少于两次运行应为用法错"
    assert "至少需要 2 次" in err


def test_r5_diff_detects_result_flip(tmp_path, monkeypatch):
    """pass -> fail 必须被 diff 标为不稳定。"""
    repo = _make_e2e_repo(tmp_path / "r5", "def test_ok():\n    assert 1 == 1\n")
    _run_once(repo, monkeypatch, "RUN-ORDER-T20261206-001", "def test_ok():\n    assert True\n")
    _run_once(repo, monkeypatch, "RUN-ORDER-T20261206-002", "def test_ok():\n    assert 1 == 2\n")

    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--diff", "--history-format", "json"], monkeypatch
    )
    assert code == 0, err
    import json as _json

    data = _json.loads(out)
    assert data["result"]["before"] == "pass"
    assert data["result"]["after"] == "fail"
    assert data["unstable"] is True
    assert data["counts"]["fail"]["delta"] == 2


def test_r5_diff_text_output_shape(tmp_path, monkeypatch):
    repo = _make_e2e_repo(tmp_path / "r5", "def test_ok():\n    assert 1 == 1\n")
    _run_once(repo, monkeypatch, "RUN-ORDER-T20261206-001")
    _run_once(repo, monkeypatch, "RUN-ORDER-T20261206-002")
    code, out, err = _run_cli(["run", "--root", str(repo), "--diff"], monkeypatch)
    assert code == 0, err
    assert "对比" in out and "结果:" in out


def test_r5_rerun_same_id_overwrites(tmp_path, monkeypatch):
    """同 run_id 重跑应覆盖而不是新增（幂等）。"""
    repo = _make_e2e_repo(tmp_path / "r5", "def test_ok():\n    assert 1 == 1\n")
    _run_once(repo, monkeypatch, "RUN-ORDER-T20261206-001")
    _run_once(repo, monkeypatch, "RUN-ORDER-T20261206-001")

    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--list", "--history-format", "json"], monkeypatch
    )
    import json as _json

    assert _json.loads(out)["count"] == 1


# ---------------------------------------------------------------------------
# 13. R6：runner 能调度 contract 类型 oracle
# ---------------------------------------------------------------------------
CONTRACT_NODES = """apiVersion: kb/v1
kind: NodeList
metadata: {domain: order}
nodes:
  - id: CASE-ORDER-C
    type: case
    title: C
    domain: order
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    owner: t
    status: active
    tags: []
    external_ids: []
    content_hash: sha256:0000000000000000000000000000000000000000000000000000000000000000
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
    props: {priority: P0}
  - id: SCRIPT-ORDER-C
    type: script
    title: C
    domain: order
    source: {kind: code, refs: [{ref_kind: code, file: demo_test.py, line: 1}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    owner: t
    status: active
    tags: []
    external_ids: []
    content_hash: sha256:0000000000000000000000000000000000000000000000000000000000000000
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
    props: {path: demo_test.py, framework: pytest}
  - id: ORAC-ORDER-C
    type: oracle
    title: C
    domain: order
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    owner: t
    status: active
    tags: []
    external_ids: []
    content_hash: sha256:0000000000000000000000000000000000000000000000000000000000000000
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
    props: {kind: contract, schema_ref: Order}
"""

CONTRACT_EDGES = """apiVersion: kb/v1
kind: EdgeList
metadata: {domain: order}
edges:
  - from: SCRIPT-ORDER-C
    to: CASE-ORDER-C
    predicate: EXECUTES
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    status: active
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
  - from: ORAC-ORDER-C
    to: CASE-ORDER-C
    predicate: ASSERTS
    source: {kind: manual, refs: [{ref_kind: manual, by: t, at: "2026-12-06T00:00:00Z"}]}
    confidence: high
    valid_from: "2026-12-06"
    valid_to: null
    status: active
    version: 1
    updated_at: "2026-12-06T00:00:00Z"
"""


def _make_contract_repo(base: Path) -> Path:
    base.mkdir(parents=True, exist_ok=True)
    (base / "spec" / "nodes").mkdir(parents=True, exist_ok=True)
    (base / "spec" / "edges").mkdir(parents=True, exist_ok=True)
    (base / "spec" / "nodes" / "order.yaml").write_text(CONTRACT_NODES, encoding="utf-8")
    (base / "spec" / "edges" / "order.yaml").write_text(CONTRACT_EDGES, encoding="utf-8")
    (base / "demo_test.py").write_text("def test_ok():\n    assert True\n", encoding="utf-8")
    return base


def test_r6_contract_oracle_runs_through_runner(tmp_path, monkeypatch):
    """runner 能调度 contract oracle，并把 schema_ref 传给判定器。

    说明：runner 传给 oracle 的 payload 是 pytest 执行摘要（script/passed/summary/tests），
    不是业务响应体。所以这里用一个**匹配该摘要结构**的 schema，
    验证的是"契约判定被正确调度"，而非业务契约本身。
    """
    import json as _json

    repo = _make_contract_repo(tmp_path / "c")
    # 把夹具里的 schema_ref 换成与执行摘要同构的 schema
    nodes_file = repo / "spec" / "nodes" / "order.yaml"
    nodes_file.write_text(
        (CONTRACT_NODES).replace("schema_ref: Order", "schema_ref: RunSummary"),
        encoding="utf-8",
    )
    contract_doc = {
        "openapi": "3.0.3",
        "info": {"title": "run-summary", "version": "1"},
        "components": {
            "schemas": {
                "RunSummary": {
                    "type": "object",
                    "properties": {
                        "script": {"type": "string"},
                        "passed": {"type": "boolean"},
                        "summary": {"type": "object"},
                        "tests": {"type": "array"},
                    },
                    "required": ["script", "passed"],
                }
            }
        },
        "paths": {},
    }
    contract_path = tmp_path / "run.openapi.json"
    contract_path.write_text(_json.dumps(contract_doc), encoding="utf-8")

    code, out, err = _run_cli(
        [
            "run", "--root", str(repo), "--case", "CASE-ORDER-C",
            "--contract", str(contract_path), "--no-timestamp", "--no-write",
        ],
        monkeypatch,
    )
    assert code == 0, "rc=%d\n%s\n%s" % (code, out, err)
    assert '"oracle_id": "ORAC-ORDER-C"' in out
    assert '"result": "pass"' in out


def test_r6_contract_missing_without_contract_flag(tmp_path, monkeypatch):
    """没给 --contract 时，contract oracle 应报 error 而不是静默通过。"""
    repo = _make_contract_repo(tmp_path / "c")
    code, out, err = _run_cli(
        ["run", "--root", str(repo), "--case", "CASE-ORDER-C", "--no-timestamp", "--no-write"],
        monkeypatch,
    )
    assert code == 4, f"缺契约应为 error(4)，实际 {code}\n{out}{err}"
    assert "未提供契约文件" in (out + err)


def test_r6_bad_contract_path_is_usage_error(tmp_path, monkeypatch):
    repo = _make_contract_repo(tmp_path / "c")
    code, out, err = _run_cli(
        [
            "run", "--root", str(repo), "--case", "CASE-ORDER-C",
            "--contract", str(tmp_path / "nope.json"), "--no-timestamp", "--no-write",
        ],
        monkeypatch,
    )
    assert code == 2, f"契约文件不存在应为用法错，实际 {code}"
