"""M1 验收：kb check 的错误码、确定性、降级、信封合法性。"""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path

import jsonschema
import pytest

from kb.cli import main
from tests.fixtures.cases import cases, link_schemas, write_repo

REPO = Path(__file__).resolve().parent.parent


def run(args: list[str], monkeypatch) -> tuple[int, str]:
    buffer = io.StringIO()
    monkeypatch.setattr(sys, "stdout", buffer)
    code = main(args)
    return code, buffer.getvalue()


def make(tmp_path: Path, **kwargs) -> Path:
    root = write_repo(tmp_path, **kwargs)
    link_schemas(root, REPO)
    return root


def test_golden_spec_passes(monkeypatch):
    code, text = run(["check", "--root", str(REPO), "--no-timestamp", "--no-drift"], monkeypatch)
    envelope = json.loads(text)
    assert code == 0, envelope
    assert envelope["status"] in {"pass", "warn"}
    assert envelope["summary"]["errors"] == 0


@pytest.mark.parametrize("case", cases(), ids=[c["name"] for c in cases()])
def test_negative_case(tmp_path, monkeypatch, case):
    root = make(
        tmp_path,
        nodes=case.get("nodes") or [],
        edges=case.get("edges") or [],
        raw_nodes=case.get("raw_nodes"),
        files=case.get("files"),
    )
    extra = () if case.get("drift") else ("--no-drift",)
    code, text = run(["check", "--root", str(root), "--no-timestamp", *extra], monkeypatch)
    envelope = json.loads(text)
    assert code == 1, f"{case['name']} 未阻断: {json.dumps(envelope, ensure_ascii=False)[:600]}"
    hits = [
        item
        for item in envelope["items"]
        if item["code"] == case["code"] and item["subject"]["id"] == case["subject"]
    ]
    assert hits, (
        f"{case['name']} 未命中 {case['code']}/{case['subject']}: "
        f"{json.dumps(envelope['items'], ensure_ascii=False)[:800]}"
    )


def test_envelope_matches_schema(monkeypatch):
    _, text = run(["check", "--root", str(REPO), "--no-timestamp", "--no-drift"], monkeypatch)
    schema = json.loads((REPO / "schema" / "report.schema.json").read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(schema).validate(json.loads(text))


def test_deterministic_output(monkeypatch):
    _, first = run(["check", "--root", str(REPO), "--no-timestamp", "--no-drift"], monkeypatch)
    _, second = run(["check", "--root", str(REPO), "--no-timestamp", "--no-drift"], monkeypatch)
    assert first == second


def test_missing_edges_dir_is_degraded(tmp_path, monkeypatch):
    root = make(tmp_path, nodes=[], edges=[], with_edges_dir=False)
    (root / "spec" / "nodes" / "order.yaml").write_text("apiVersion: kb/v1\nnodes: []\n", encoding="utf-8")
    code, text = run(["check", "--root", str(root), "--no-timestamp", "--no-drift"], monkeypatch)
    envelope = json.loads(text)
    assert code == 4, envelope
    assert envelope["status"] == "degraded"
    assert envelope["degraded_sources"]


def test_strict_promotes_warnings(monkeypatch):
    code, text = run(
        ["check", "--root", str(REPO), "--no-timestamp", "--no-drift", "--strict"], monkeypatch
    )
    assert code == 1
    assert json.loads(text)["status"] == "fail"


def test_usage_error_returns_2(monkeypatch):
    code, _ = run(["check", "--root", "Z:/definitely-missing"], monkeypatch)
    assert code == 2
