"""M5 验收：Vue 适配器 —— 路由、testid 定位器、调用归一化与 CALLS。"""
from __future__ import annotations

import io
import json
import shutil
import sys
from pathlib import Path

from kb.adapters.vue import VueAdapter
from kb.cli import main

REPO = Path(__file__).resolve().parent.parent
GOLDEN = REPO / "tests" / "golden" / "vue-mini"
OPENAPI = REPO / "tests" / "golden" / "openapi" / "order.openapi.json"


def extract(root: Path = GOLDEN) -> dict:
    return VueAdapter().extract({"root": root, "repo_root": root, "commit": "9f2c1ab"})


def run(args: list[str], monkeypatch) -> tuple[int, dict]:
    buffer = io.StringIO()
    monkeypatch.setattr(sys, "stdout", buffer)
    code = main(args)
    return code, json.loads(buffer.getvalue())


def test_routes_extracted():
    routes = [f for f in extract()["facts"] if f["kind"] == "ui_route"]
    paths = {f["attrs"]["path"] for f in routes}
    assert paths == {"/orders", "/orders/:id"}


def test_testid_locators_without_class_selectors():
    locators = [f for f in extract()["facts"] if f["kind"] == "ui_locator"]
    selectors = {f["attrs"]["selector"] for f in locators}
    assert '[data-testid="approve-btn"]' in selectors
    assert all("class" not in s for s in selectors)
    assert all(f["attrs"]["page_route"] for f in locators if f["attrs"]["selector"].startswith("[data-testid"))


def test_call_urls_normalized():
    calls = [f for f in extract()["facts"] if f["kind"] == "ui_call"]
    urls = {(f["attrs"]["method"], f["attrs"]["url"]) for f in calls}
    assert ("POST", "/orders/{id}/approve") in urls
    assert ("GET", "/orders/{id}") in urls
    assert ("GET", "/orders") in urls


def test_adapter_deterministic():
    assert extract() == extract()


def test_calls_join_openapi_paths(tmp_path, monkeypatch):
    repo = tmp_path / "repo"
    shutil.copytree(REPO / "schema", repo / "schema")
    (repo / ".kb").mkdir(parents=True)
    shutil.copy(REPO / ".kb" / "policy.yaml", repo / ".kb" / "policy.yaml")
    shutil.copytree(GOLDEN, repo / "web")

    code, env = run(
        [
            "build",
            "--root",
            str(repo),
            "--domain",
            "order",
            "--openapi",
            str(OPENAPI),
            "--frontend",
            str(repo / "web"),
            "--write",
            "--no-timestamp",
        ],
        monkeypatch,
    )
    assert code == 0, env

    import yaml

    spec = yaml.safe_load((repo / "spec" / "edges" / "order.yaml").read_text(encoding="utf-8"))
    calls = [e for e in spec["edges"] if e["predicate"] == "CALLS"]
    assert calls, "未生成任何 CALLS 边"
    assert all(e["from"].startswith("PAGE-") and e["to"].startswith("API-") for e in calls)

    code, env = run(["check", "--root", str(repo), "--no-timestamp"], monkeypatch)
    assert code == 0, json.dumps(env, ensure_ascii=False)[:800]
    assert env["summary"]["errors"] == 0
