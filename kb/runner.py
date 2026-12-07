"""runner：选 → 跑 → 判（R2）。

职责边界（D-1 / D-4）：
  - **只读** spec：从 CASE / SCRIPT / ORAC 节点选出要跑什么，绝不改写 spec/nodes/
  - **pytest 是被调用方**：调用 pytest + --json-report，解析结果，不重新实现断言
  - **判定四态**：pass / fail / error / skip；error 不计入失败率

产出：
  - RUN-* 节点（写 spec/runs/，与资产本体隔离）
  - RAN_AS 边（RUN -> SCRIPT）
  - 退出码 0/1/2/3/4（与 kb check 对齐）
"""
from __future__ import annotations

import json
import subprocess
import sys
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from kb.loader import Item, SpecData, load_spec
from kb.model import node_hash
from kb.contract import ContractSet, evaluate_contract
from kb.oracle import (
    ERROR,
    FAIL,
    PASS,
    SKIP,
    OracleResult,
    evaluate_oracle,
    skip_oracle,
)

# 退出码（与 kb check 对齐）
EXIT_OK = 0
EXIT_FAIL = 1
EXIT_USAGE = 2
EXIT_INTERNAL = 3
EXIT_ERROR = 4

RUNS_DIR = Path("spec") / "runs"
LOGS_DIR = Path(".kb") / "runs"


# ---------------------------------------------------------------------------
# 选择
# ---------------------------------------------------------------------------
@dataclass
class Selection:
    cases: list[Item] = field(default_factory=list)
    scripts: list[Item] = field(default_factory=list)
    oracles: dict[str, list[Item]] = field(default_factory=dict)  # case_id -> oracles
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (case_id, 原因)
    notes: list[str] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "cases": len(self.cases),
            "scripts": len(self.scripts),
            "oracles": sum(len(v) for v in self.oracles.values()),
            "skipped_no_script": sum(1 for _, r in self.skipped if "script" in r),
            "skipped_no_oracle": sum(1 for _, r in self.skipped if "oracle" in r),
        }


def _adjacency(spec: SpecData) -> dict[str, list[Item]]:
    """按 from 索引边，便于按谓词反查。"""
    out: dict[str, list[Item]] = {}
    for edge in spec.edges:
        out.setdefault(str(edge.data.get("from")), []).append(edge)
    return out


def _edges_from(spec: SpecData, predicate: str) -> list[Item]:
    return [e for e in spec.edges if e.data.get("predicate") == predicate]


def select(
    spec: SpecData,
    *,
    case_ids: Iterable[str] | None = None,
    event_ids: Iterable[str] | None = None,
) -> Selection:
    """按 case / event 选出 scripts 与 oracles。

    规则（D-3）：
      - 用例没有 SCRIPT（EXECUTES 入边）→ skip，原因 "no script"
      - 用例没有 ORACLE（ASSERTS 入边）→ skip，原因 "no oracle"
    两者都不进分母。
    """
    selection = Selection()
    by_id = {item.id: item for item in spec.nodes}

    wanted = set(case_ids or [])
    if event_ids:
        # event -> case：COVERS 边的 to 是 event
        for edge in _edges_from(spec, "COVERS"):
            if edge.data.get("to") in set(event_ids):
                wanted.add(str(edge.data.get("from")))

    # case -> scripts（EXECUTES: script -> case）
    script_by_case: dict[str, list[Item]] = {}
    for edge in _edges_from(spec, "EXECUTES"):
        script_by_case.setdefault(str(edge.data.get("to")), []).append(by_id.get(str(edge.data.get("from")), edge))

    # case/script -> oracles（ASSERTS: oracle -> case/script）
    oracle_by_target: dict[str, list[Item]] = {}
    for edge in _edges_from(spec, "ASSERTS"):
        oracle_by_target.setdefault(str(edge.data.get("to")), []).append(
            by_id.get(str(edge.data.get("from")), edge)
        )

    candidates = [by_id[cid] for cid in sorted(wanted) if cid in by_id]
    missing = sorted(set(wanted) - set(by_id))
    for cid in missing:
        selection.notes.append(f"指定的 case 不存在: {cid}")

    for case in candidates:
        scripts = [s for s in script_by_case.get(case.id, []) if isinstance(s, Item)]
        oracles = [o for o in oracle_by_target.get(case.id, []) if isinstance(o, Item)]
        # oracle 也可能挂在 script 上
        for script in scripts:
            oracles.extend(
                o for o in oracle_by_target.get(script.id, []) if isinstance(o, Item) and o not in oracles
            )

        if not scripts:
            selection.skipped.append((case.id, "no script（无 EXECUTES 入边）"))
            continue
        if not oracles:
            selection.skipped.append((case.id, "no oracle（无 ASSERTS 入边）"))
            continue

        selection.cases.append(case)
        selection.scripts.extend(scripts)
        selection.oracles[case.id] = oracles

    return selection


# ---------------------------------------------------------------------------
# 跑 pytest
# ---------------------------------------------------------------------------
@dataclass
class ScriptRun:
    script_id: str
    path: str
    ok: bool
    duration_ms: int
    stdout: str = ""
    stderr: str = ""
    report: dict | None = None
    error: str | None = None


def _decode(raw: bytes | None) -> str:
    """容错解码子进程输出：优先 UTF-8，失败回退 GBK（Windows 控制台默认编码）。"""
    if not raw:
        return ""
    for encoding in ("utf-8", "gbk", "latin-1"):
        try:
            return raw.decode(encoding)
        except UnicodeDecodeError:
            continue
    return raw.decode("utf-8", errors="replace")


def _script_path(script: Item) -> Path | None:
    raw = (script.data.get("props") or {}).get("path")
    return Path(raw) if raw else None


def run_scripts(
    scripts: list[Item],
    *,
    root: Path,
    timeout: int = 300,
    extra_args: list[str] | None = None,
) -> list[ScriptRun]:
    """依次执行 script（单机串行，不做分布式调度）。"""
    results: list[ScriptRun] = []
    for script in scripts:
        path = _script_path(script)
        if path is None:
            results.append(
                ScriptRun(
                    script_id=script.id,
                    path="",
                    ok=False,
                    duration_ms=0,
                    error="script 缺少 props.path",
                )
            )
            continue
        target = path if path.is_absolute() else root / path
        if not target.exists():
            results.append(
                ScriptRun(
                    script_id=script.id,
                    path=str(path),
                    ok=False,
                    duration_ms=0,
                    error=f"脚本文件不存在: {target}",
                )
            )
            continue

        report_path = root / LOGS_DIR / f"{script.id}.json"
        report_path.parent.mkdir(parents=True, exist_ok=True)
        cmd = [
            sys.executable,
            "-m",
            "pytest",
            str(target),
            "-o",
            "addopts=",
            "-q",
            "--json-report",
            f"--json-report-file={report_path}",
            *(extra_args or []),
        ]
        started = time.perf_counter()
        # 不用 text=True/encoding：Windows 下 pytest 输出可能是 GBK 混排，
        # 硬解 UTF-8 会在 subprocess 读取线程里抛 UnicodeDecodeError（真实踩过）。
        proc = subprocess.run(cmd, capture_output=True, timeout=timeout)
        duration_ms = int((time.perf_counter() - started) * 1000)
        stdout = _decode(proc.stdout)
        stderr = _decode(proc.stderr)

        report: dict | None = None
        if report_path.is_file():
            try:
                report = json.loads(report_path.read_text(encoding="utf-8"))
            except json.JSONDecodeError:
                report = None

        log_dir = root / LOGS_DIR / script.id
        log_dir.mkdir(parents=True, exist_ok=True)
        (log_dir / "stdout.log").write_text(stdout, encoding="utf-8")
        (log_dir / "stderr.log").write_text(stderr, encoding="utf-8")

        results.append(
            ScriptRun(
                script_id=script.id,
                path=str(path),
                ok=proc.returncode == 0,
                duration_ms=duration_ms,
                stdout=stdout,
                stderr=stderr,
                report=report,
            )
        )
    return results


# ---------------------------------------------------------------------------
# pytest 结果 -> 四态
# ---------------------------------------------------------------------------
def classify_pytest(report: dict | None, returncode: int) -> str:
    """把 pytest 的结果映射到四态。

    映射规则：
      - 没有 report（插件缺失/崩溃）→ error
      - summary 里 error/failed 数量 > 0 → 分别映射
      - 全 passed 或全 skipped → pass / skip
    """
    if not report:
        return ERROR
    summary = report.get("summary") or {}
    failed = int(summary.get("failed") or 0)
    errors = int(summary.get("error") or summary.get("errors") or 0)
    passed = int(summary.get("passed") or 0)
    skipped = int(summary.get("skipped") or 0)

    if failed > 0:
        return FAIL
    if errors > 0:
        return ERROR
    if passed > 0:
        return PASS
    if skipped > 0:
        return SKIP
    return ERROR if returncode != 0 else SKIP


# ---------------------------------------------------------------------------
# 判定（调 oracle）
# ---------------------------------------------------------------------------
def error_result(oracle_id: str, message: str) -> OracleResult:
    """构造一个 ERROR 结果（用于环境/配置问题，避免被算成 fail）。"""
    return OracleResult(oracle_id=oracle_id, result=ERROR, message=message)


def evaluate_for_case(
    selection: Selection,
    case_id: str,
    payload: Any,
    *,
    evidence: dict | None = None,
    trace: list[str] | None = None,
    contract: Any | None = None,
) -> list[OracleResult]:
    """对某个 case 的所有 oracle 求值。

    支持两类 oracle（O1 assert / O2 contract），共用四态与三段式信息。
    """
    results: list[OracleResult] = []
    for oracle in selection.oracles.get(case_id, []):
        props = oracle.data.get("props") or {}
        kind = props.get("kind", "assert")

        if kind == "assert":
            expressions = props.get("fields") or []
            if not expressions:
                results.append(skip_oracle(oracle.id, "assert oracle 未定义 fields"))
                continue
            for index, expression in enumerate(expressions):
                results.append(
                    evaluate_oracle(
                        oracle.id if len(expressions) == 1 else f"{oracle.id}-{index + 1}",
                        str(expression),
                        payload,
                        message=props.get("message", ""),
                        evidence=evidence,
                        trace=trace or [case_id],
                    )
                )
            continue

        if kind == "contract":
            schema_ref = props.get("schema_ref")
            if not schema_ref:
                results.append(skip_oracle(oracle.id, "contract oracle 未定义 schema_ref"))
                continue
            if contract is None:
                results.append(
                    error_result(oracle.id, "未提供契约文件（contract=None），无法做契约校验")
                )
                continue
            results.append(
                evaluate_contract(
                    oracle.id,
                    contract=contract,
                    schema_ref=str(schema_ref),
                    payload=payload,
                    fields=[str(f) for f in (props.get("fields") or [])],
                    message=props.get("message", ""),
                    evidence=evidence,
                    trace=trace or [case_id],
                )
            )
            continue

        if kind == "visual":
            from kb.visual import evaluate_visual

            results.append(
                evaluate_visual(
                    oracle.id, props, payload,
                    evidence=evidence,
                    trace=trace or [case_id],
                )
            )
            continue

        results.append(skip_oracle(oracle.id, f"暂不支持的 oracle 类型: {kind}"))
    return results


# ---------------------------------------------------------------------------
# 汇总
# ---------------------------------------------------------------------------
def aggregate(results: Iterable[OracleResult], script_runs: Iterable[ScriptRun]) -> dict[str, Any]:
    """整体结果：error 优先于 fail，fail 优先于 skip，全 pass 才 pass。"""
    oracle_list = list(results)
    run_list = list(script_runs)

    counts = {PASS: 0, FAIL: 0, ERROR: 0, SKIP: 0}
    for item in oracle_list:
        counts[item.result] = counts.get(item.result, 0) + 1

    script_results = [classify_pytest(run.report, 0 if run.ok else 1) for run in run_list]
    for state in script_results:
        counts[state] = counts.get(state, 0) + 1

    if counts[ERROR]:
        overall = ERROR
    elif counts[FAIL]:
        overall = FAIL
    elif counts[PASS]:
        overall = PASS
    else:
        overall = SKIP

    return {"result": overall, "counts": counts}


def exit_code_for(result: str) -> int:
    return {
        PASS: EXIT_OK,
        SKIP: EXIT_OK,
        FAIL: EXIT_FAIL,
        ERROR: EXIT_ERROR,
    }.get(result, EXIT_INTERNAL)


# ---------------------------------------------------------------------------
# 落盘：RUN-* 节点
# ---------------------------------------------------------------------------
def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def run_id(domain: str, when: datetime | None = None, seq: int = 1) -> str:
    """生成 RUN ID。

    契约要求每段以字母开头（`^[A-Z]{2,10}(-[A-Z][A-Z0-9]*)+(-[0-9]{1,3})?$`），
    所以日期段要加 `T` 前缀写成 `T20261206`，序号单独成段（最多 3 位）。
    例：RUN-ORDER-T20261206-001
    """
    stamp = (when or datetime.now(timezone.utc)).strftime("%Y%m%d")
    return f"RUN-{domain.upper()}-T{stamp}-{seq:03d}"


def build_run_node(
    *,
    run: str,
    domain: str,
    result: str,
    started_at: str,
    duration_ms: int,
    env: str | None,
    commit: str | None,
    log_ref: str | None,
    counts: dict[str, int],
    owner: str = "kb",
) -> dict:
    props: dict[str, Any] = {
        "result": result,
        "started_at": started_at,
        "duration_ms": duration_ms,
        "counts": counts,
    }
    if env:
        props["env"] = env
    if commit:
        props["commit"] = commit
    if log_ref:
        props["log_ref"] = log_ref
    node = {
        "id": run,
        "type": "run",
        "title": f"执行 {run}",
        "domain": domain,
        "source": {"kind": "code", "refs": [{"ref_kind": "code", "file": "kb/runner.py", "line": 1}]},
        "confidence": "high",
        "valid_from": started_at[:10],
        "valid_to": None,
        "owner": owner,
        "status": "active",
        "tags": [],
        "external_ids": [],
        "content_hash": "",
        "version": 1,
        "updated_at": started_at,
        "props": props,
    }
    # 契约要求 content_hash；用与 kb build 相同的语义哈希，保证可校验
    node["content_hash"] = node_hash(node)
    return node


def build_ran_as_edges(run: str, scripts: Iterable[Item], *, source_ref: dict) -> list[dict]:
    edges: list[dict] = []
    for script in scripts:
        edges.append(
            {
                "from": run,
                "to": script.id,
                "predicate": "RAN_AS",
                "source": {"kind": "code", "refs": [source_ref]},
                "confidence": "high",
                "valid_from": source_ref.get("at", "1970-01-01")[:10],
                "valid_to": None,
                "status": "active",
            }
        )
    return edges


def _existing_run_edges(path: Path) -> list[dict]:
    import yaml

    if not path.is_file():
        return []
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return []
    return [e for e in (data.get("edges") or []) if isinstance(e, dict)]


def write_runs(root: Path, domain: str, nodes: list[dict], edges: list[dict]) -> Path:
    """只写 spec/runs/，绝不碰 spec/nodes/（D-1）。

    R5：**追加合并**而不是覆盖 —— 之前的实现每次重写整个文件，
    第一个 RUN 记录会被第二次运行直接抹掉（历史丢失）。
    """
    import yaml

    out = Path(root) / RUNS_DIR
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{domain}.yaml"
    existing = load_runs(root, domain)
    merged_nodes = merge_run_nodes(existing, nodes)
    document = {
        "apiVersion": "kb/v1",
        "kind": "NodeList",
        "metadata": {"domain": domain, "scope": "runs"},
        "nodes": merged_nodes,
    }
    path.write_text(
        "# 执行记录（由 kb run 生成，不参与资产本体）\n"
        + yaml.safe_dump(document, sort_keys=False, allow_unicode=True, width=200),
        encoding="utf-8",
    )
    edge_path = out / f"{domain}.edges.yaml"
    merged_edges = merge_edges(_existing_run_edges(edge_path), list(edges or []))
    if merged_edges:
        edge_document = {
            "apiVersion": "kb/v1",
            "kind": "EdgeList",
            "metadata": {"domain": domain, "scope": "runs"},
            "edges": merged_edges,
        }
        edge_path.write_text(
            "# 执行记录的边（RAN_AS）\n"
            + yaml.safe_dump(edge_document, sort_keys=False, allow_unicode=True, width=200),
            encoding="utf-8",
        )
    return path


# ---------------------------------------------------------------------------
# R5：运行历史（读 / 合并 / 对比）
# ---------------------------------------------------------------------------
def load_runs(root: Path, domain: str | None = None) -> list[dict]:
    """读取 spec/runs/*.yaml 里的 RUN 节点（按 started_at 升序）。

    只读、不改写；文件不存在返回空列表（首次运行是正常状态，不是错误）。
    """
    import yaml

    runs_dir = Path(root) / RUNS_DIR
    if not runs_dir.is_dir():
        return []
    pattern = f"{domain}.yaml" if domain else "*.yaml"
    found: list[dict] = []
    for path in sorted(runs_dir.glob(pattern)):
        if path.name.endswith(".edges.yaml"):
            continue
        try:
            data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
        except (OSError, yaml.YAMLError):
            continue
        for node in data.get("nodes") or []:
            if isinstance(node, dict) and node.get("type") == "run":
                found.append(node)
    found.sort(key=lambda n: (str((n.get("props") or {}).get("started_at") or ""), str(n.get("id"))))
    return found


def merge_run_nodes(existing: list[dict], new_nodes: list[dict]) -> list[dict]:
    """按 id 合并：同 ID 覆盖（重跑同 run_id），其余保留。结果按 started_at 排序。"""
    merged: dict[str, dict] = {str(n.get("id")): n for n in existing}
    for node in new_nodes:
        merged[str(node.get("id"))] = node
    out = list(merged.values())
    out.sort(key=lambda n: (str((n.get("props") or {}).get("started_at") or ""), str(n.get("id"))))
    return out


def merge_edges(existing: list[dict], new_edges: list[dict]) -> list[dict]:
    """按 (from,predicate,to) 去重合并。"""
    key = lambda e: (e.get("from"), e.get("predicate"), e.get("to"))
    merged: dict[tuple, dict] = {key(e): e for e in existing}
    for edge in new_edges:
        merged[key(edge)] = edge
    return [merged[k] for k in sorted(merged, key=lambda k: (str(k[0]), str(k[1]), str(k[2])))]


def summarize_runs(runs: Iterable[dict]) -> dict:
    """按 result 汇总（四态计数）。"""
    counts = {PASS: 0, FAIL: 0, ERROR: 0, SKIP: 0}
    for node in runs:
        result = str((node.get("props") or {}).get("result") or ERROR)
        counts[result] = counts.get(result, 0) + 1
    return counts


def render_run_line(node: dict) -> str:
    """供 `kb run --list` 输出的一行摘要（人读，也便于 diff）。"""
    props = node.get("props") or {}
    return (
        f"{node.get('id')}	"
        f"{props.get('started_at')}	"
        f"{props.get('result')}	"
        f"{(props.get('duration_ms') or 0)}ms	"
        f"env={props.get('env') or '-'}"
    )


def diff_runs(previous: dict, current: dict) -> dict:
    """对比两次运行：结果变化与四态计数变化（用于连续两次可 diff）。"""
    pprops = previous.get("props") or {}
    cprops = current.get("props") or {}

    def _counts(props):
        raw = props.get("counts") or {}
        return {k: int(raw.get(k) or 0) for k in (PASS, FAIL, ERROR, SKIP)}

    before = _counts(pprops)
    after = _counts(cprops)
    return {
        "previous": previous.get("id"),
        "current": current.get("id"),
        "result": {
            "before": pprops.get("result"),
            "after": cprops.get("result"),
            "changed": pprops.get("result") != cprops.get("result"),
        },
        "counts": {
            key: {"before": before[key], "after": after[key], "delta": after[key] - before[key]}
            for key in (PASS, FAIL, ERROR, SKIP)
        },
        "unstable": pprops.get("result") != cprops.get("result"),
    }


def render_failure_report(results: Iterable[OracleResult]) -> str:
    """三段式失败信息汇总。"""
    lines: list[str] = []
    for item in results:
        if item.result in (FAIL, ERROR):
            lines.append(item.render())
            lines.append("")
    return "\n".join(lines).rstrip()
