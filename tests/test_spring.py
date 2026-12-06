"""M4 验收：Spring 适配器 —— 路径拼接、PreAuthorize、状态迁移、DTO。"""
from __future__ import annotations

import io
import json
import shutil
import sys
from pathlib import Path

from kb.adapters.spring import SpringAdapter
from kb.cli import main

REPO = Path(__file__).resolve().parent.parent
GOLDEN = REPO / "tests" / "golden" / "spring-mini"

EXPECTED_ROUTES = {
    ("GET", "/api/orders/{id}"),
    ("POST", "/api/orders/{id}/approve"),
    ("POST", "/api/orders/{id}/cancel"),
}


def extract(root: Path = GOLDEN) -> dict:
    return SpringAdapter().extract({"root": root, "repo_root": root, "commit": "9f2c1ab"})


def run(args: list[str], monkeypatch) -> tuple[int, dict]:
    buffer = io.StringIO()
    monkeypatch.setattr(sys, "stdout", buffer)
    code = main(args)
    return code, json.loads(buffer.getvalue())


def test_routes_join_class_and_method_path():
    routes = [f for f in extract()["facts"] if f["kind"] == "http_route"]
    actual = {(f["attrs"]["method"], f["attrs"]["path"]) for f in routes}
    assert actual == EXPECTED_ROUTES
    assert len(actual) / len(EXPECTED_ROUTES) >= 1.0  # recall


def test_preauthorize_becomes_auth_guard():
    facts = extract()["facts"]
    approve = next(
        f for f in facts if f["kind"] == "http_route" and f["attrs"]["path"].endswith("/approve")
    )
    assert approve["attrs"]["auth"] == "hasRole('FINANCE')"
    assert approve["attrs"]["handler_ref"] == "OrderController#approve"
    guards = [f for f in facts if f["kind"] == "guard" and f["attrs"]["guard_kind"] == "auth"]
    assert any(g["attrs"]["role"] == "FINANCE" for g in guards)


def test_enum_and_transitions():
    facts = extract()["facts"]
    enum = next(f for f in facts if f["kind"] == "state_enum")
    assert enum["attrs"]["enum"] == "OrderStatus"
    assert {"PENDING", "APPROVED", "CANCELLED"} <= set(enum["attrs"]["values"])
    assert {"from": "PENDING", "to": "APPROVED"} in enum["attrs"]["transitions"]


def test_dto_fields_and_constraints():
    facts = extract()["facts"]
    dto = next(f for f in facts if f["kind"] == "schema_def" and f["attrs"]["name"] == "ApproveRequest")
    fields = {f["name"]: f for f in dto["attrs"]["fields"]}
    assert set(fields) == {"orderId", "remark"}
    assert fields["orderId"].get("required") is True
    assert "NotBlank" in fields["orderId"]["constraints"]


def test_adapter_deterministic_and_evidence_complete():
    adapter = SpringAdapter()
    first = adapter.extract({"root": GOLDEN, "repo_root": GOLDEN, "commit": "9f2c1ab"})
    second = adapter.extract({"root": GOLDEN, "repo_root": GOLDEN, "commit": "9f2c1ab"})
    assert first == second
    for fact in first["facts"]:
        for ref in fact["evidence"]:
            if ref["ref_kind"] == "code":
                assert ref.get("snippet_hash"), fact


def test_precision_on_golden(tmp_path):
    """precision = 抽到的路由中正确的比例（目标 ≥0.9）。"""
    root = tmp_path / "src"
    shutil.copytree(GOLDEN / "src", root)
    routes = [f for f in extract(root)["facts"] if f["kind"] == "http_route"]
    correct = [f for f in routes if (f["attrs"]["method"], f["attrs"]["path"]) in EXPECTED_ROUTES]
    assert len(routes) / max(len(EXPECTED_ROUTES), 1) >= 0.9
    assert len(correct) == len(routes)


def test_build_and_check_end_to_end(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    shutil.copytree(REPO / "schema", repo / "schema")
    (repo / ".kb").mkdir(parents=True)
    shutil.copy(REPO / ".kb" / "policy.yaml", repo / ".kb" / "policy.yaml")
    shutil.copytree(GOLDEN / "src", repo / "src")

    code, env = run(
        ["build", "--root", str(repo), "--domain", "order", "--backend", str(repo / "src"), "--write", "--no-timestamp"],
        monkeypatch,
    )
    assert code == 0, env
    assert env["summary"]["metrics"]["nodes"] >= 4

    code, env = run(["check", "--root", str(repo), "--no-timestamp"], monkeypatch)
    assert code == 0, json.dumps(env, ensure_ascii=False)[:800]
    assert env["summary"]["errors"] == 0
    assert env["summary"]["metrics"]["drift_drifted"] == 0


def test_state_evidence_points_at_service(tmp_path):
    """回归：状态迁移写在 Service 里时，证据必须带上 Service（否则影响面为 0）。"""
    root = tmp_path / "src"
    shutil.copytree(GOLDEN / "src", root)
    facts = [f for f in extract(root)["facts"] if f["kind"] == "state_enum"]
    files = {ref["file"] for fact in facts for ref in fact["evidence"]}
    assert any(f.endswith("OrderService.java") for f in files), files


def _built_repo(tmp_path, monkeypatch) -> Path:
    repo = tmp_path / "repo"
    shutil.copytree(REPO / "schema", repo / "schema")
    (repo / ".kb").mkdir(parents=True)
    shutil.copy(REPO / ".kb" / "policy.yaml", repo / ".kb" / "policy.yaml")
    shutil.copytree(GOLDEN / "src", repo / "src")
    code, env = run(
        ["build", "--root", str(repo), "--domain", "order", "--backend", str(repo / "src"), "--write", "--no-timestamp"],
        monkeypatch,
    )
    assert code == 0, env
    return repo


def test_impact_from_service_file(tmp_path, monkeypatch):
    repo = _built_repo(tmp_path, monkeypatch)
    code, env = run(
        [
            "impact",
            "--root",
            str(repo),
            "--files",
            "src/main/java/com/demo/order/OrderService.java",
            "--no-timestamp",
        ],
        monkeypatch,
    )
    assert code == 0
    ids = {i["subject"]["id"] for i in env["items"]}
    assert "ST-ORDER-ORDERSTATUS" in ids, ids
    assert any(i.startswith("EV-ORDER-") for i in ids), f"改 Service 应经 GUARDS 影响事件: {ids}"


def test_drift_detected_on_evidence_line(tmp_path, monkeypatch):
    repo = _built_repo(tmp_path, monkeypatch)
    import yaml

    spec = yaml.safe_load((repo / "spec" / "nodes" / "order.yaml").read_text(encoding="utf-8"))
    state = next(n for n in spec["nodes"] if n["type"] == "state")
    refs = [r for r in state["source"]["refs"] if r["file"].endswith("OrderService.java")]
    assert refs, "状态迁移证据必须带上 Service 文件"
    ref = refs[0]
    path = repo / ref["file"]
    lines = path.read_text(encoding="utf-8").splitlines()
    original = lines[ref["line"] - 1]
    lines[ref["line"] - 1] = original.replace("APPROVED", "REJECTED") if "APPROVED" in original else original + " // touched"
    assert lines[ref["line"] - 1] != original, f"未能改动证据行: {original!r}"
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")

    code, env = run(["check", "--root", str(repo), "--no-timestamp"], monkeypatch)
    assert code == 1, env
    assert any(
        i["code"] == "E006" and i["subject"]["id"] == state["id"] for i in env["items"]
    ), env["summary"]["by_code"]


def test_transition_guards_link_events(tmp_path, monkeypatch):
    """① 状态迁移必须回连到事件：GUARDS(state -> event)，且证据覆盖 Service + Controller。"""
    repo = _built_repo(tmp_path, monkeypatch)
    import yaml

    edges = yaml.safe_load((repo / "spec" / "edges" / "order.yaml").read_text(encoding="utf-8"))["edges"]
    guards = [e for e in edges if e["predicate"] == "GUARDS"]
    assert len(guards) == 2, guards
    assert {e["assert"] for e in guards} == {"state == PENDING"}
    assert all(e["from"] == "ST-ORDER-ORDERSTATUS" for e in guards)
    assert all(e["to"].startswith("EV-") for e in guards)
    files = {r["file"].split("/")[-1] for e in guards for r in e["source"]["refs"]}
    assert files == {"OrderService.java", "OrderController.java"}, files


def test_guards_survive_check(tmp_path, monkeypatch):
    repo = _built_repo(tmp_path, monkeypatch)
    code, env = run(["check", "--root", str(repo), "--no-timestamp"], monkeypatch)
    assert code == 0, env
    assert env["summary"]["errors"] == 0
    assert env["summary"]["metrics"]["drift_drifted"] == 0


def test_unresolvable_transition_is_not_guessed():
    adapter = SpringAdapter()
    graph = {"A#x": set(), "B#y": {"C#z"}, "B#w": set()}
    # 调用链不通且方法名不同 -> 不猜
    assert adapter._resolve_handlers("C#z", graph, ["A#x"], "z") == {}
    # 直接命中 -> high
    assert adapter._resolve_handlers("B#w", graph, ["B#w"], "w") == {"B#w": "high"}
    # 只有同方法名（命名约定）-> medium，不当成强证据
    assert adapter._resolve_handlers("C#signal", graph, ["D#signal"], "signal") == {"D#signal": "medium"}
