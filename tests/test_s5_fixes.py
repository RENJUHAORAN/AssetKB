"""S5 缺陷修复的回归测试（先写测试，在旧代码上应为红）。

覆盖：
  PF-010  无参 @GetMapping 不得吞掉下一行 @Operation 的括号
  PF-011  api 层 .js 里的 http 调用必须被抽取
  PF-012  裸 setStatus(X) 也应产出状态迁移
  PF-014  扫描必须排除 node_modules / dist，且跳过同名目录
  PF-013  定位器无法归属页面时必须写 degraded
"""
from __future__ import annotations

import shutil
from pathlib import Path

import pytest

from kb.adapters.spring import SpringAdapter
from kb.adapters.vue import VueAdapter

REPO = Path(__file__).resolve().parent.parent


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _extract_spring(root: Path) -> dict:
    return SpringAdapter().extract({"root": root, "repo_root": root, "commit": "deadbee"})


def _extract_vue(root: Path) -> dict:
    return VueAdapter().extract({"root": root, "repo_root": root, "commit": "deadbee"})


# ---------------------------------------------------------------------------
# PF-010
# ---------------------------------------------------------------------------
CONTROLLER_NO_ARGS = """package demo;

import io.swagger.v3.oas.annotations.Operation;
import org.springframework.web.bind.annotation.*;

@RestController
@RequestMapping("/api/books")
public class BookController {

    @GetMapping
    @Operation(summary = "分页查询图书，支持关键字")
    public Object list() {
        return null;
    }

    @PostMapping
    @Operation(summary = "新增图书")
    public Object create(@RequestBody Object request) {
        return null;
    }

    @GetMapping("/{id}")
    public Object get(@PathVariable String id) {
        return null;
    }
}
"""


def test_pf010_no_arg_mapping_does_not_eat_next_annotation(tmp_path):
    root = tmp_path / "src"
    _write(root / "demo" / "BookController.java", CONTROLLER_NO_ARGS)

    routes = {
        (f["attrs"]["method"], f["attrs"]["path"])
        for f in _extract_spring(root)["facts"]
        if f["kind"] == "http_route"
    }

    assert ("GET", "/api/books") in routes, f"无参 @GetMapping 丢失: {routes}"
    assert ("POST", "/api/books") in routes, f"无参 @PostMapping 丢失: {routes}"
    assert ("GET", "/api/books/{id}") in routes
    # 关键回归：任何路径都不得包含中文注解文本
    for _, path in routes:
        assert "分页" not in path and "新增" not in path, f"路径被 @Operation 污染: {path}"


def test_pf010_multiline_mapping_still_supported(tmp_path):
    """跨行注解仍要能解析（不能一刀切"只看同一行"）。"""
    root = tmp_path / "src"
    _write(
        root / "demo" / "MultiController.java",
        """package demo;
import org.springframework.web.bind.annotation.*;
@RestController
public class MultiController {
    @RequestMapping(
        value = "/api/multi",
        method = RequestMethod.GET
    )
    public Object multi() { return null; }
}
""",
    )
    routes = {
        (f["attrs"]["method"], f["attrs"]["path"])
        for f in _extract_spring(root)["facts"]
        if f["kind"] == "http_route"
    }
    assert ("GET", "/api/multi") in routes, routes


# ---------------------------------------------------------------------------
# PF-011
# ---------------------------------------------------------------------------
API_MODULE = """import http from './http'

export function listLoans(params) {
  return http.get('/loans', { params })
}

export function borrowBook(payload) {
  return http.post('/loans', payload)
}
"""

VIEW_IMPORTING = """<template>
  <div><button data-testid="refresh" @click="refresh">刷新</button></div>
</template>

<script setup>
import { listLoans } from '@/api/loans'
async function refresh() {
  await listLoans({})
}
</script>
"""


def test_pf011_api_module_calls_are_extracted(tmp_path):
    root = tmp_path / "web"
    _write(root / "src" / "api" / "loans.js", API_MODULE)

    calls = [
        (f["attrs"]["method"], f["attrs"]["url"])
        for f in _extract_vue(root)["facts"]
        if f["kind"] == "ui_call"
    ]
    assert ("GET", "/loans") in calls, f"api 层的 http.get 未抽取: {calls}"
    assert ("POST", "/loans") in calls, f"api 层的 http.post 未抽取: {calls}"


def test_pf011_call_attributed_to_importing_view(tmp_path):
    root = tmp_path / "web"
    _write(root / "src" / "api" / "loans.js", API_MODULE)
    _write(
        root / "src" / "router" / "index.js",
        """const routes = [
  { path: '/loans', name: 'loans', component: () => import('@/views/LoansView.vue') }
]
""",
    )
    _write(root / "src" / "views" / "LoansView.vue", VIEW_IMPORTING)

    facts = _extract_vue(root)["facts"]
    calls = [f for f in facts if f["kind"] == "ui_call"]
    attributed = [f for f in calls if f["attrs"].get("page_route") == "/loans"]
    assert attributed, [f["attrs"] for f in calls]


# ---------------------------------------------------------------------------
# PF-012
# ---------------------------------------------------------------------------
SERVICE_BARE_SETSTATUS = """package demo;

public class LoanService {

    public Loan borrow(Long memberId, Long bookId) {
        Loan loan = new Loan();
        loan.setStatus(LoanStatus.BORROWED);
        return loan;
    }

    public Loan returnBook(Long loanId) {
        Loan loan = new Loan();
        if (loan.getStatus() == LoanStatus.BORROWED) {
            loan.setStatus(LoanStatus.RETURNED);
        }
        return loan;
    }
}
"""


ENUM_SOURCE = """package demo;

public enum LoanStatus {
    BORROWED,
    RETURNED,
    OVERDUE
}
"""


def test_pf012_bare_set_status_produces_transition(tmp_path):
    root = tmp_path / "src"
    _write(root / "demo" / "LoanService.java", SERVICE_BARE_SETSTATUS)
    _write(root / "demo" / "LoanStatus.java", ENUM_SOURCE)

    states = [f for f in _extract_spring(root)["facts"] if f["kind"] == "state_enum"]
    enum_fact = next((f for f in states if f["attrs"]["enum"] == "LoanStatus"), None)
    assert enum_fact is not None, "未识别 LoanStatus 枚举"

    transitions = {(t["from"], t["to"]) for t in enum_fact["attrs"].get("transitions") or []}
    # 裸 setStatus 产生的迁移：from 记为 *（未知源状态）
    assert any(to == "BORROWED" for _, to in transitions), f"裸 setStatus 未产迁移: {transitions}"
    # 带守卫的迁移仍要保留
    assert ("BORROWED", "RETURNED") in transitions, transitions


def test_pf012_transition_evidence_points_at_line(tmp_path):
    root = tmp_path / "src"
    _write(root / "demo" / "LoanService.java", SERVICE_BARE_SETSTATUS)
    _write(root / "demo" / "LoanStatus.java", ENUM_SOURCE)

    facts = _extract_spring(root)["facts"]
    enum_fact = next(f for f in facts if f["kind"] == "state_enum" and f["attrs"]["enum"] == "LoanStatus")
    files = {e["file"] for e in enum_fact["evidence"]}
    assert any(e.endswith("LoanService.java") for e in files), files


# ---------------------------------------------------------------------------
# PF-014
# ---------------------------------------------------------------------------
def test_pf014_ignores_node_modules_and_directories(tmp_path):
    root = tmp_path / "web"
    _write(root / "src" / "api" / "loans.js", API_MODULE)
    _write(root / "node_modules" / "lib" / "bundle.js", API_MODULE)
    _write(root / "dist" / "assets" / "index.js", API_MODULE)
    # 关键：建一个名字就叫 xxx.js 的**目录**（真实仓出现过）
    (root / "node_modules" / "decimal.js").mkdir(parents=True, exist_ok=True)
    _write(root / "node_modules" / "decimal.js" / "inner.js", API_MODULE)

    doc = _extract_vue(root)
    facts = doc["facts"]
    files = {e["file"] for f in facts for e in f["evidence"]}
    assert not any("node_modules" in f for f in files), f"扫进了 node_modules: {files}"
    assert not any(f.startswith("dist/") for f in files), f"扫进了 dist: {files}"
    notes = (doc.get("degraded") or {}).get("notes") or []
    assert not any("Permission denied" in n for n in notes), notes


# ---------------------------------------------------------------------------
# PF-013
# ---------------------------------------------------------------------------
def test_pf013_unattributed_locator_reports_degraded(tmp_path):
    root = tmp_path / "web"
    _write(
        root / "src" / "components" / "Standalone.vue",
        """<template>
  <div><button aria-label="孤立按钮">x</button></div>
</template>
""",
    )
    doc = _extract_vue(root)
    locators = [f for f in doc["facts"] if f["kind"] == "ui_locator"]
    assert locators, "定位器未抽取"
    assert all(not f["attrs"].get("page_route") for f in locators)
    notes = (doc.get("degraded") or {}).get("notes") or []
    assert any("定位器" in n or "locator" in n.lower() for n in notes), notes


# ---------------------------------------------------------------------------
# PF-029 / PF-030：变量配对 + 只建模生产路径 + 未知源状态不产 guard
# ---------------------------------------------------------------------------
CROSS_VAR_SERVICE = """package demo;

public class LoanService {
    public Loan borrow(Member member, Book book) {
        Loan loan = new Loan();
        if (member.getStatus() == MemberStatus.SUSPENDED) {
            throw new IllegalStateException("suspended");
        }
        loan.setStatus(LoanStatus.BORROWED);
        return loan;
    }
}
"""

ENUM_LOAN = "package demo;\npublic enum LoanStatus { BORROWED, RETURNED }\n"


def test_pf030_guard_must_match_same_variable(tmp_path):
    """member.getStatus() 的守卫不得配到 loan.setStatus() 上。"""
    root = tmp_path / "src"
    _write(root / "demo" / "LoanService.java", CROSS_VAR_SERVICE)
    _write(root / "demo" / "LoanStatus.java", ENUM_LOAN)

    facts = _extract_spring(root)["facts"]
    enum_fact = next(f for f in facts if f["kind"] == "state_enum")
    transitions = {(t["from"], t["to"]) for t in enum_fact["attrs"]["transitions"]}
    assert ("*", "BORROWED") in transitions, f"应记为源状态未知: {transitions}"
    assert not any(frm == "SUSPENDED" for frm, _ in transitions), f"跨变量守卫被误配: {transitions}"


def test_pf030_unknown_source_does_not_emit_guard(tmp_path):
    """源状态为 * 的迁移不得产出 `state == *` 这种假 guard。"""
    root = tmp_path / "src"
    _write(root / "demo" / "LoanService.java", CROSS_VAR_SERVICE)
    _write(root / "demo" / "LoanStatus.java", ENUM_LOAN)
    _write(root / "demo" / "LoanController.java", CONTROLLER_NO_ARGS)

    facts = _extract_spring(root)["facts"]
    expressions = {f["attrs"].get("expression") for f in facts if f["kind"] == "guard"}
    assert "*" != "".join(str(e) for e in expressions if e)
    assert not any(e and e.endswith("== *") for e in expressions), expressions


def test_pf029_test_files_are_excluded(tmp_path):
    root = tmp_path / "src"
    _write(root / "main" / "demo" / "LoanService.java", SERVICE_BARE_SETSTATUS)
    _write(root / "main" / "demo" / "LoanStatus.java", ENUM_LOAN)
    _write(
        root / "test" / "demo" / "LoanServiceTest.java",
        "package demo;\npublic class LoanServiceTest {\n"
        "    void t() { Loan l = new Loan(); l.setStatus(LoanStatus.BORROWED); }\n}\n",
    )

    doc = _extract_spring(root)
    files = {e["file"] for f in doc["facts"] for e in f["evidence"]}
    assert not any("test/" in f or "Test.java" in f for f in files), files
    notes = (doc.get("degraded") or {}).get("notes") or []
    assert any("测试文件" in n for n in notes), notes
