"""CI 配置自检：防止 workflow 写了但实际跑不了。

背景：AssetKB 是**工具库**，没有前端源码。`locator-contract.yml` 曾在仓库里
无条件跑 `kb probe --frontend frontend/src`，导致每次 CI 必红。
本测试把这类"配置与现实不符"的问题挡在合并前。
"""
from __future__ import annotations

from pathlib import Path

import yaml

REPO = Path(__file__).resolve().parent.parent
WORKFLOWS = REPO / ".github" / "workflows"


def _load(name: str) -> dict:
    return yaml.safe_load((WORKFLOWS / name).read_text(encoding="utf-8"))


def _job_steps(workflow: dict, job: str) -> list[dict]:
    return workflow["jobs"][job].get("steps") or []


# ---------------------------------------------------------------------------
# 1. locator-contract 必须默认关闭（本仓无 frontend/src）
# ---------------------------------------------------------------------------
def test_locator_contract_is_disabled_by_default():
    workflow = _load("locator-contract.yml")
    job = next(iter(workflow["jobs"].values()))
    condition = job.get("if")
    assert condition is not None, "locator-contract 必须带 if 条件（本仓无 frontend/src）"
    assert "false" in str(condition).lower(), (
        f"locator-contract 默认应为关闭状态，实际 if={condition!r}"
    )


def test_locator_contract_validates_frontend_dir_before_probe():
    """即使被启用，也要先检查目录存在，给出可读错误而不是 probe 崩。"""
    workflow = _load("locator-contract.yml")
    steps = next(iter(workflow["jobs"].values())).get("steps") or []
    names = [step.get("name", "") for step in steps]
    probe_index = next(
        (i for i, step in enumerate(steps) if "probe" in (step.get("run") or "")),
        None,
    )
    assert probe_index is not None, "找不到 probe 步骤"
    guard_index = next(
        (i for i, name in enumerate(names) if "前端目录" in name or "frontend" in name.lower()),
        None,
    )
    assert guard_index is not None, f"probe 之前必须先校验前端目录，现有步骤: {names}"
    assert guard_index < probe_index, "目录校验步骤必须排在 probe 之前"


# ---------------------------------------------------------------------------
# 2. 本仓真实可跑的 workflow：kb.yml
# ---------------------------------------------------------------------------
def test_kb_workflow_uses_repo_relative_out_dir():
    text = (WORKFLOWS / "kb.yml").read_text(encoding="utf-8")
    assert "ci-out/" in text, "kb.yml 应把 CI 产物写到 ci-out/，不要污染 reports/"
    assert "--out reports/check.json" not in text


def test_kb_workflow_pytest_isolated_from_addopts():
    """仓库里没有 pytest.ini，但 addopts 若被外部注入会让 -q 失效；显式置空最稳。"""
    text = (WORKFLOWS / "kb.yml").read_text(encoding="utf-8")
    assert 'addopts=""' in text or "addopts=" in text


def test_kb_workflow_fetches_base_branch_for_incremental():
    text = (WORKFLOWS / "kb.yml").read_text(encoding="utf-8")
    if "--changed-only" in text:
        assert "git fetch" in text, "--changed-only 依赖 origin/<base>，必须先 git fetch"


# ---------------------------------------------------------------------------
# 3. pre-commit：不能用依赖 git diff 的 changed-only
# ---------------------------------------------------------------------------
def test_precommit_does_not_use_changed_only():
    text = (REPO / ".pre-commit-config.yaml").read_text(encoding="utf-8")
    assert "--changed-only" not in text, (
        "pre-commit 在首次提交/浅克隆下没有 origin/main，changed-only 会直接失败"
    )


# ---------------------------------------------------------------------------
# 4. GitLab CI 同样要 fetch base 分支
# ---------------------------------------------------------------------------
def test_gitlab_ci_fetches_base_branch():
    text = (REPO / ".gitlab-ci.yml").read_text(encoding="utf-8")
    if "--changed-only" in text:
        assert "git fetch" in text, "GitLab CI 的 changed-only 同样需要 fetch base 分支"


# ---------------------------------------------------------------------------
# 5. 所有 workflow 必须能被 YAML 解析（语法错误在 GitHub 上只表现为"不运行"）
# ---------------------------------------------------------------------------
def test_all_workflows_are_valid_yaml():
    for path in sorted(WORKFLOWS.glob("*.yml")):
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        assert isinstance(data, dict), f"{path.name} 不是合法 workflow"
        assert "jobs" in data, f"{path.name} 缺少 jobs"
