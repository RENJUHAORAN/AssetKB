"""台账自检：结构、ID、枚举、证据可定位、MD 与 YAML 一致。"""
from __future__ import annotations

import json
import re
from pathlib import Path

import jsonschema
import pytest
import yaml

REPO = Path(__file__).resolve().parent.parent
SCHEMA = json.loads((REPO / "docs" / "pitfalls.schema.json").read_text(encoding="utf-8"))
YAML_PATH = REPO / "docs" / "pitfalls.yaml"
MD_PATH = REPO / "docs" / "PITFALLS.md"

PROXY_METRICS = {
    "coverage_ceiling",
    "contract_corrections",
    "doc_drift_count",
    "degraded_sources",
    "scope_exclusion",
    "measurement_bias",
    "manual_adjudication",
}

STAGE_TITLES = {
    "contract": "契约设计",
    "adapter": "抽取 / 适配器",
    "modeling": "建模",
    "process": "组织 / 流程",
    "ops": "运维 / 工具链",
}


@pytest.fixture(scope="module")
def ledger() -> dict:
    data = yaml.safe_load(YAML_PATH.read_text(encoding="utf-8"))
    jsonschema.Draft202012Validator(SCHEMA).validate(data)
    return data


def test_schema_valid(ledger):
    assert ledger["ledger_version"] == "1.0"
    assert ledger["entries"], "台账不能为空"


def test_ids_unique_and_sequential(ledger):
    ids = [entry["id"] for entry in ledger["entries"]]
    assert len(ids) == len(set(ids)), "ID 重复"
    assert ids == [f"PF-{index:03d}" for index in range(1, len(ids) + 1)], "ID 必须连续且不复用"


def test_evidence_locatable(ledger):
    problems: list[str] = []
    for entry in ledger["entries"]:
        for ref in entry["evidence"]:
            external = ref.startswith("external:")
            raw = ref[len("external:") :] if external else ref
            path_text, _, line_text = raw.rpartition(":")
            path = Path(path_text)
            if not path.is_absolute():
                path = REPO / path
            if not path.exists():
                if external:
                    continue  # 外部仓可能不在本机，允许离线
                problems.append(f"{entry['id']}: 文件不存在 {ref}")
                continue
            if path.is_file():
                total = len(path.read_text(encoding="utf-8", errors="ignore").splitlines())
                line = int(line_text)
                if line < 1 or line > total:
                    problems.append(f"{entry['id']}: 行号越界 {ref}（共 {total} 行）")
    assert not problems, problems


def test_unscored_entries_declare_proxy(ledger):
    problems = []
    for entry in ledger["entries"]:
        if entry["counts_toward_precision"]:
            continue
        proxy = entry.get("proxy_metric")
        if proxy not in PROXY_METRICS:
            problems.append(f"{entry['id']}: proxy_metric={proxy!r} 未在口径表登记")
    assert not problems, problems


def test_markdown_matches_ledger(ledger):
    text = MD_PATH.read_text(encoding="utf-8")
    heads = re.findall(r"^### (PF-\d{3}) (.+)$", text, re.M)
    ids_md = [head[0] for head in heads]
    ids_yaml = [entry["id"] for entry in ledger["entries"]]
    # MD 按 stage 分组，顺序与 YAML 不同；比对“集合 + 条数”，不比对顺序
    assert len(ids_md) == len(ids_yaml), "PITFALLS.md 与 pitfalls.yaml 条数不一致"
    assert sorted(ids_md) == sorted(ids_yaml), "PITFALLS.md 与 pitfalls.yaml 条目集不一致"
    titles = {head[0]: head[1].strip() for head in heads}
    for entry in ledger["entries"]:
        assert titles[entry["id"]] == entry["title"], f"{entry['id']} 标题不一致"


def test_markdown_documents_rules(ledger):
    text = MD_PATH.read_text(encoding="utf-8")
    for stage in STAGE_TITLES.values():
        assert stage in text, f"缺少分组标题: {stage}"
    for metric in PROXY_METRICS:
        assert metric in text, f"口径表缺少替代指标: {metric}"
    assert "coverage_ceiling" in text and "不计入" in text


def test_ledger_size(ledger):
    # 计划基线 27 条；新增必须真实发生过（ID 连续、证据可定位由其它用例保证）
    assert len(ledger["entries"]) >= 27, "台账不应少于计划基线 27 条"
