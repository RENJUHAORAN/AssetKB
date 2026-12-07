"""G4 脚本生成测试：从 CASE + API 生成 pytest 脚本。

覆盖：
  1. 生成脚本 → 合法 pytest 文件（可 collect）
  2. SCRIPT 节点 + EXECUTES 边正确构造
  3. 同输入 → 同输出（P1 确定性）
  4. 不存在的 case → 报错
  5. --write 写入文件 + spec
"""
from __future__ import annotations

import ast
import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from kb.generate import generate_script, write_script, GENERATOR_VERSION
from kb.loader import load_spec

REPO = Path(__file__).resolve().parent.parent


def _load_spec():
    return load_spec(REPO)


def test_generate_produces_valid_python():
    """生成的脚本是合法 Python（能被 ast.parse）。"""
    spec = _load_spec()
    result = generate_script(spec, "CASE-ORDER-APPROVE-MAIN")
    # 必须能被 ast 解析
    ast.parse(result.content)
    # 必须有 test_ 函数
    tree = ast.parse(result.content)
    funcs = [n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    assert any(f.startswith("test_") for f in funcs), f"应有 test_ 函数: {funcs}"


def test_generate_script_has_api_info():
    """生成的脚本包含 API 信息（method + path）。"""
    spec = _load_spec()
    result = generate_script(spec, "CASE-ORDER-APPROVE-MAIN")
    assert "POST" in result.content or "GET" in result.content, "应有 HTTP method"
    assert "/orders/" in result.content or "path" in result.content, "应有 API path"
    assert result.api_summary, "api_summary 不应为空"


def test_script_node_and_edge():
    """SCRIPT 节点 + EXECUTES 边正确构造。"""
    spec = _load_spec()
    result = generate_script(spec, "CASE-ORDER-APPROVE-MAIN")

    # SCRIPT 节点
    node = result.node
    assert node["type"] == "script"
    assert node["id"].startswith("SCRIPT-")
    assert node["props"]["framework"] == "pytest"
    assert node["props"]["generated"] is True
    assert node["props"]["generator_version"] == GENERATOR_VERSION
    assert node["props"]["path"].endswith(".py")

    # EXECUTES 边
    edge = result.edge
    assert edge["from"] == result.script_id
    assert edge["to"] == "CASE-ORDER-APPROVE-MAIN"
    assert edge["predicate"] == "EXECUTES"


def test_deterministic_same_input_same_output():
    """P1 确定性：同输入同输出。"""
    spec = _load_spec()
    r1 = generate_script(spec, "CASE-ORDER-APPROVE-MAIN")
    r2 = generate_script(spec, "CASE-ORDER-APPROVE-MAIN")
    assert r1.content == r2.content, "同输入脚本内容必须一致"
    assert r1.script_id == r2.script_id, "同输入 script_id 必须一致"


def test_nonexistent_case_raises():
    """不存在的 case → ValueError。"""
    spec = _load_spec()
    with pytest.raises(ValueError, match="不存在"):
        generate_script(spec, "CASE-NONEXISTENT-999")


def test_generated_script_collectable_by_pytest(tmp_path):
    """生成的脚本能被 pytest collect（语法合法 + 有测试函数）。"""
    spec = _load_spec()
    result = generate_script(spec, "CASE-ORDER-APPROVE-MAIN")
    script_file = tmp_path / "test_generated.py"
    script_file.write_text(result.content, encoding="utf-8")

    # 用 pytest --collect-only 验证
    proc = subprocess.run(
        [sys.executable, "-m", "pytest", str(script_file), "--collect-only", "-q", "-o", "addopts="],
        capture_output=True, text=True, timeout=30,
    )
    assert proc.returncode in (0, 5), f"pytest collect 失败: {proc.stderr}"
    assert "test_" in proc.stdout or "test_" in proc.stderr, "应 collect 到 test_ 函数"


def test_write_script_creates_file(tmp_path):
    """write_script 写入文件系统。"""
    spec = _load_spec()
    result = generate_script(spec, "CASE-ORDER-APPROVE-MAIN", domain="order")
    path = write_script(tmp_path, result)
    assert path.exists()
    assert path.suffix == ".py"
    content = path.read_text(encoding="utf-8")
    assert "import pytest" in content
    assert "def test_" in content


def test_generate_includes_case_steps():
    """生成的脚本包含 case steps。"""
    spec = _load_spec()
    result = generate_script(spec, "CASE-ORDER-APPROVE-MAIN")
    # CASE-ORDER-APPROVE-MAIN 的 steps 包含 "POST /orders/{id}/approve"
    case = next(n for n in spec.nodes if n.id == "CASE-ORDER-APPROVE-MAIN")
    steps = case.data.get("props", {}).get("steps") or []
    if steps:
        for step in steps:
            # step 的关键词应出现在脚本里（作为注释或函数名）
            assert any(w in result.content for w in str(step).split()[:2]), \
                f"step '{step}' 应出现在脚本中"


def test_cli_generate_dry_run():
    """kb generate --case（无 --write）输出 JSON。"""
    proc = subprocess.run(
        [sys.executable, "-m", "kb", "generate", "--case", "CASE-ORDER-APPROVE-MAIN", "--no-timestamp"],
        capture_output=True, timeout=30, cwd=str(REPO),
    )
    stdout = proc.stdout.decode("utf-8", errors="replace")
    assert proc.returncode == 0, f"kb generate 失败: {proc.stderr.decode('utf-8', errors='replace')}"
    d = json.loads(stdout)
    assert d["command"] == "generate"
    assert d["status"] == "pass"
    assert d["script_id"].startswith("SCRIPT-")
    assert "content" in d
