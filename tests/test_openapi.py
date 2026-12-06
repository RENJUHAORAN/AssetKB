"""M3 验收：OpenAPI 垂直切片 —— facts 保真、build/check 全绿、重跑字节一致。"""
from __future__ import annotations

import io
import json
import shutil
import sys
from pathlib import Path

import pytest

from kb.adapters.openapi import OpenAPIAdapter
from kb.cli import main

REPO = Path(__file__).resolve().parent.parent
OPENAPI = REPO / "tests" / "golden" / "openapi" / "order.openapi.json"


def copy_contract(root: Path) -> Path:
    shutil.copytree(REPO / "schema", root / "schema", dirs_exist_ok=True)
    (root / ".kb").mkdir(parents=True, exist_ok=True)
    shutil.copy(REPO / ".kb" / "policy.yaml", root / ".kb" / "policy.yaml")
    return root


def run(args: list[str], monkeypatch) -> tuple[int, dict]:
    buffer = io.StringIO()
    monkeypatch.setattr(sys, "stdout", buffer)
    code = main(args)
    return code, json.loads(buffer.getvalue())


@pytest.fixture()
def repo(tmp_path):
    return copy_contract(tmp_path / "repo")


def test_adapter_extracts_every_operation():
    doc = OpenAPIAdapter().extract({"files": [OPENAPI], "repo_root": str(REPO), "commit": "9f2c1ab"})
    routes = [f for f in doc["facts"] if f["kind"] == "http_route"]
    schemas = [f for f in doc["facts"] if f["kind"] == "schema_def"]
    assert len(routes) == 25
    assert len(schemas) == 24
    assert all(f["evidence"] for f in doc["facts"])
    assert doc["adapter"]["coverage"]["http_route"] == 1.0


def test_adapter_is_deterministic():
    adapter = OpenAPIAdapter()
    options = {"files": [OPENAPI], "repo_root": str(REPO), "commit": "9f2c1ab"}
    assert adapter.extract(options) == adapter.extract(options)


def test_build_then_check_is_green(repo, monkeypatch):
    code, env = run(
        ["build", "--root", str(repo), "--domain", "order", "--openapi", str(OPENAPI), "--write", "--no-timestamp"],
        monkeypatch,
    )
    assert code == 0, env
    assert env["summary"]["metrics"]["facts"] == 63
    assert env["summary"]["metrics"]["nodes"] >= 25

    code, env = run(["check", "--root", str(repo), "--no-timestamp", "--no-drift"], monkeypatch)
    assert code == 0, env
    assert env["summary"]["errors"] == 0
    assert env["summary"]["metrics"]["evidence_completeness"] == 1.0


def test_rebuild_does_not_change_bytes(repo, monkeypatch):
    args = ["build", "--root", str(repo), "--domain", "order", "--openapi", str(OPENAPI), "--write", "--no-timestamp"]
    run(args, monkeypatch)
    before = (repo / "spec" / "nodes" / "order.yaml").read_bytes()
    code, env = run(args, monkeypatch)
    after = (repo / "spec" / "nodes" / "order.yaml").read_bytes()
    assert code == 0
    assert env["summary"]["metrics"]["nodes_updated"] == 0
    assert env["summary"]["metrics"]["edges_updated"] == 0
    assert before == after


def test_generated_api_matches_source_contract(repo, monkeypatch):
    """抽样核对：生成的 api 节点 method/path 必须与契约逐条一致（precision 100%）。"""
    run(["build", "--root", str(repo), "--domain", "order", "--openapi", str(OPENAPI), "--write", "--no-timestamp"], monkeypatch)
    source = json.loads(OPENAPI.read_text(encoding="utf-8"))
    expected = {
        (method.upper(), path)
        for path, item in source["paths"].items()
        for method in item
    }
    import yaml

    spec = yaml.safe_load((repo / "spec" / "nodes" / "order.yaml").read_text(encoding="utf-8"))
    actual = {
        (n["props"]["method"], n["props"]["path"])
        for n in spec["nodes"]
        if n["type"] == "api"
    }
    assert actual == expected
