"""G1 文档适配器测试：md/html 解析 → doc_section facts → kb build 生成 REQ-*。

覆盖：
  1. 解析 md → 产出 doc_section fact，fact_id 确定性
  2. 验收条件抽取正确（列表项 + "应当/必须" 语句）
  3. 标题归一化去中文注解（PF-026）
  4. 不支持的格式 → degraded 有记录（PF-013）
  5. kb build --docs --write → 生成 REQ-* 节点 → kb check exit 0
  6. HTML 解析
  7. 缺验收条件 → degraded 提示
"""
from __future__ import annotations

import json
from pathlib import Path

import pytest

from kb.adapters.doc import DocAdapter, _normalize_title
from kb.registry import Registry
from kb.synth import synthesize

REPO = Path(__file__).resolve().parent.parent
REGISTRY = Registry.load(REPO / "schema" / "registry.yaml")
FIXTURE = REPO / "tests" / "golden" / "doc-mini" / "requirements.md"
TODAY = "2026-05-20"


def _extract(files: list[str], notes_output: list | None = None):
    adapter = DocAdapter()
    result = adapter.extract({
        "repo_root": str(REPO),
        "commit": "9f2c1ab",
        "files": files,
    })
    return result


def test_md_parses_to_doc_section_facts():
    """解析 md → 产出 doc_section fact，fact_id 确定性。"""
    doc = _extract([str(FIXTURE)])
    facts = doc.get("facts") or []
    # 4 个 ## 标题段（含"系统配置说明"）
    doc_facts = [f for f in facts if f["kind"] == "doc_section"]
    assert len(doc_facts) >= 3, f"应至少解析出 3 个需求段，实际 {len(doc_facts)}"

    # 确定性：同输入同 fact_id
    doc2 = _extract([str(FIXTURE)])
    ids1 = [f["fact_id"] for f in doc["facts"]]
    ids2 = [f["fact_id"] for f in doc2["facts"]]
    assert ids1 == ids2, "同输入 fact_id 必须一致（P1 确定性）"


def test_acceptance_criteria_extracted():
    """验收条件抽取正确（列表项 + "应当/必须" 语句）。"""
    doc = _extract([str(FIXTURE)])
    facts = {f["attrs"].get("title", ""): f for f in doc["facts"] if f["kind"] == "doc_section"}

    # "订单审批（Order Approve）" 应有 4 条验收条件
    approve = facts.get("订单审批（Order Approve）")
    assert approve is not None, f"标题未找到: {list(facts.keys())}"
    criteria = approve["attrs"]["acceptance_criteria"]
    assert len(criteria) == 4, f"订单审批应有 4 条验收条件，实际 {len(criteria)}: {criteria}"
    assert any("FINANCE" in c for c in criteria)
    assert any("PENDING" in c for c in criteria)
    assert any("APPROVED" in c for c in criteria)


def test_title_normalization_removes_chinese():
    """PF-026：标题归一化去中文注解。"""
    # "订单审批（Order Approve）" → ORDER-APPROVE
    seed = _normalize_title("订单审批（Order Approve）")
    assert seed == "ORDER-APPROVE", f"归一化结果: {seed}"

    # "借书流程（Borrow Flow）" → BORROW-FLOW
    seed2 = _normalize_title("借书流程（Borrow Flow）")
    assert seed2 == "BORROW-FLOW", f"归一化结果: {seed2}"

    # 纯中文标题 → UNNAMED
    seed3 = _normalize_title("还书流程")
    assert seed3 == "UNNAMED", f"纯中文归一化结果: {seed3}"


def test_unsupported_format_degraded():
    """PF-013：不支持的格式 → degraded 有记录。"""
    # 创建一个 .txt 文件
    tmp = FIXTURE.parent / "test.txt"
    tmp.write_text("hello", encoding="utf-8")
    try:
        doc = _extract([str(tmp)])
        degraded = doc.get("degraded") or {}
        notes = degraded.get("notes") or []
        assert any("不支持" in n for n in notes), f"degraded 应记录不支持格式: {notes}"
    finally:
        tmp.unlink()


def test_missing_criteria_degraded():
    """缺验收条件的段落 → degraded 提示。"""
    doc = _extract([str(FIXTURE)])
    degraded = doc.get("degraded") or {}
    notes = degraded.get("notes") or []
    assert any("缺验收条件" in n for n in notes), f"degraded 应记录缺验收条件: {notes}"


def test_kb_build_generates_req_nodes(tmp_path):
    """kb build --docs → synth → 生成 REQ-* 节点。"""
    doc = _extract([str(FIXTURE)])
    facts_list = doc.get("facts") or []
    assert facts_list, "应产出 facts"

    result = synthesize(
        {"facts": facts_list},
        REGISTRY,
        domain="order",
        owner="order-team",
        today=TODAY,
    )

    req_nodes = [n for n in result.nodes if n["type"] == "requirement"]
    assert len(req_nodes) >= 3, f"应生成 ≥3 个 REQ 节点，实际 {len(req_nodes)}: {[n['id'] for n in req_nodes]}"

    # 验收条件应写入 props
    for node in req_nodes:
        criteria = node["props"].get("acceptance_criteria") or []
        # "系统配置说明" 段可能为空，其余应有验收条件
        if "CONFIG" not in node["id"]:
            assert criteria, f"{node['id']} 应有验收条件"


def test_html_parsing(tmp_path):
    """HTML 解析：按 <h2> 切分，抽 <li>。"""
    html_file = tmp_path / "req.html"
    html_file.write_text(
        "<html><body>"
        "<h1>需求文档</h1>"
        "<h2>用户注册</h2>"
        "<ul><li>邮箱必须唯一</li><li>密码至少 8 位</li></ul>"
        "<h2>用户登录</h2>"
        "<ul><li>应当支持邮箱和手机号登录</li></ul>"
        "</body></html>",
        encoding="utf-8",
    )

    doc = _extract([str(html_file)])
    facts = [f for f in doc["facts"] if f["kind"] == "doc_section"]
    assert len(facts) == 2, f"应解析出 2 个需求段，实际 {len(facts)}"

    # 第一个需求段
    titles = [f["attrs"]["title"] for f in facts]
    assert "用户注册" in titles
    assert "用户登录" in titles

    # 验收条件
    reg = next(f for f in facts if f["attrs"]["title"] == "用户注册")
    assert len(reg["attrs"]["acceptance_criteria"]) == 2


def test_fact_evidence_has_file_and_line():
    """每条 fact 的 evidence 带 file + section + line。"""
    doc = _extract([str(FIXTURE)])
    for fact in doc["facts"]:
        refs = fact.get("evidence") or []
        assert len(refs) >= 1
        ref = refs[0]
        assert ref.get("ref_kind") == "doc"
        assert ref.get("file"), "evidence 必须有 file"
        assert ref.get("section"), "evidence 必须有 section"
        assert isinstance(ref.get("line"), int) and ref["line"] >= 1, "evidence 必须有 line"
