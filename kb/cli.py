"""kb CLI：build / check / reconcile / impact（契约 docs/kb-cli-contract.md）。

约定：stdout 只有报告信封；人读信息走 stderr；判定只看退出码。
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path
from typing import Any

from kb import __version__
from kb.loader import SpecData, Item, load_spec
from kb.model import Violation
from kb.policy import Policy
from kb.registry import Registry
from kb.report import build_envelope, exit_code_for, render_md
from kb.validate import validate_spec

EXIT_OK, EXIT_FAIL, EXIT_USAGE, EXIT_INTERNAL, EXIT_DEGRADED = 0, 1, 2, 3, 4


class UsageError(Exception):
    pass


# ---------------------------------------------------------------------------
# 公共
# ---------------------------------------------------------------------------
def _reconfigure_streams() -> None:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, OSError):
            pass


def _emit(envelope: dict[str, Any], fmt: str, out: str | None) -> None:
    text = (
        json.dumps(envelope, ensure_ascii=False, indent=2) + "\n"
        if fmt == "json"
        else render_md(envelope)
    )
    if out:
        Path(out).parent.mkdir(parents=True, exist_ok=True)
        Path(out).write_text(text, encoding="utf-8")
    else:
        sys.stdout.write(text)


def _root(args) -> Path:
    root = Path(getattr(args, "root", ".") or ".").resolve()
    if not root.is_dir():
        raise UsageError(f"--root 不存在: {root}")
    return root


def _registry(root: Path) -> Registry:
    path = root / "schema" / "registry.yaml"
    if not path.is_file():
        raise UsageError(f"找不到 {path}（请在仓库根执行，或用 --root 指定）")
    return Registry.load(path)


def _git(root: Path, *argv: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(root), *argv], capture_output=True, text=True, encoding="utf-8"
    )
    if proc.returncode != 0:
        raise UsageError(f"git {' '.join(argv)} 失败: {proc.stderr.strip()[:300]}")
    return proc.stdout


def _head(root: Path) -> str:
    try:
        return _git(root, "rev-parse", "--short=7", "HEAD").strip()
    except UsageError:
        return "0" * 7


def _changed_files(root: Path, base: str) -> set[str]:
    """返回变更文件集合。

    两次比较取并集（踩过的坑）：
      - `base...HEAD`：分支相对基线的提交差异 —— CI / PR 场景
      - `base`（工作区）：本地未提交改动 —— 开发场景
    只用前者会漏掉"改了还没提交"的文件，导致 --changed 静默选空。
    """
    files: set[str] = set()
    for args in (("diff", "--name-only", f"{base}...HEAD"), ("diff", "--name-only", base)):
        try:
            out = _git(root, *args)
        except UsageError:
            continue
        for line in out.splitlines():
            if line.strip():
                files.add(line.strip().replace("\\", "/"))
    return files


def _evidence_files(item: Item) -> set[str]:
    refs = ((item.data.get("source") or {}).get("refs")) or []
    return {
        str(r.get("file")).replace("\\", "/")
        for r in refs
        if isinstance(r, dict) and r.get("file")
    }


# ---------------------------------------------------------------------------
# check
# ---------------------------------------------------------------------------
def cmd_check(args) -> int:
    root = _root(args)
    registry = _registry(root)
    policy = Policy.load(Path(args.policy) if args.policy else root / ".kb" / "policy.yaml")

    spec = load_spec(root)
    scope: dict[str, Any] = {"changed_only": False, "base": None, "head": None, "domains": []}

    if args.changed_only:
        base = args.base or _git(root, "rev-parse", "--abbrev-ref", "origin/HEAD").strip() or "HEAD~1"
        changed = _changed_files(root, base)
        spec = _filter_changed(spec, changed)
        scope.update({"changed_only": True, "base": base, "head": "HEAD"})

    violations, metrics = validate_spec(
        root=root,
        spec=spec,
        registry=registry,
        schema_root=root / "schema",
        drift=not args.no_drift,
    )
    violations = policy.apply(violations, today=date.today())

    envelope = build_envelope(
        command="check",
        items=violations,
        checked=len(spec.nodes) + len(spec.edges),
        degraded=spec.degraded,
        root=str(root),
        scope=scope,
        strict=args.strict,
        timestamp=not args.no_timestamp,
        metrics=metrics,
    )
    _emit(envelope, args.format, args.out)
    code = exit_code_for(envelope)
    if code == EXIT_DEGRADED and args.strict:
        code = EXIT_FAIL
    return code


def _filter_changed(spec: SpecData, changed: set[str]) -> SpecData:
    if not changed:
        return spec
    keep_nodes = [n for n in spec.nodes if _evidence_files(n) & changed]
    keep_ids = {n.id for n in keep_nodes}
    keep_edges = [e for e in spec.edges if e.data.get("from") in keep_ids or e.data.get("to") in keep_ids]
    return SpecData(
        nodes=keep_nodes,
        edges=keep_edges,
        violations=list(spec.violations),
        degraded=list(spec.degraded),
        files=list(spec.files),
    )


# ---------------------------------------------------------------------------
# build
# ---------------------------------------------------------------------------
def _adapter_docs(args, root: Path, commit: str) -> list[dict]:
    options = {"repo_root": str(root), "commit": commit}
    docs: list[dict] = []
    if args.openapi:
        from kb.adapters.openapi import OpenAPIAdapter

        docs.append(OpenAPIAdapter().extract({**options, "files": list(args.openapi)}))
    if args.backend:
        from kb.adapters.spring import SpringAdapter

        docs.append(SpringAdapter().extract({**options, "root": args.backend}))
    if args.frontend:
        from kb.adapters.vue import VueAdapter

        docs.append(VueAdapter().extract({**options, "root": args.frontend}))
    if args.traffic:
        from kb.adapters.traffic import TrafficAdapter

        docs.append(TrafficAdapter().extract({**options, "files": list(args.traffic)}))
    if args.docs:
        from kb.adapters.doc import DocAdapter

        docs.append(DocAdapter().extract({**options, "files": list(args.docs)}))
    return docs


def cmd_build(args) -> int:
    root = _root(args)
    if not args.domain:
        raise UsageError("build 需要 --domain")
    if not any([args.openapi, args.backend, args.frontend, args.traffic, args.docs]):
        raise UsageError("至少指定一个来源：--openapi / --backend / --frontend / --traffic / --docs")

    commit = args.commit or _head(root)
    docs = _adapter_docs(args, root, commit)
    facts: dict[str, dict] = {}
    degraded: list[dict[str, str]] = []
    for doc in docs:
        for fact in doc.get("facts") or []:
            facts[fact["fact_id"]] = fact
        info = doc.get("degraded") or {}
        for note in info.get("notes") or []:
            degraded.append({"source": doc["adapter"]["name"], "reason": str(note)[:300]})
        for missing in info.get("missing_capabilities") or []:
            degraded.append(
                {"source": doc["adapter"]["name"], "reason": f"missing capability: {missing}"}
            )

    from kb.synth import synthesize

    registry = _registry(root)
    result = synthesize(
        {"facts": [facts[k] for k in sorted(facts)]},
        registry,
        domain=args.domain,
        owner=args.owner or f"{args.domain}-team",
        today=date.today().isoformat(),
    )
    for note in result.notes:
        print(f"[note] {note}", file=sys.stderr)

    summary: dict[str, Any] = {
        "facts": len(facts),
        "nodes": len(result.nodes),
        "edges": len(result.edges),
        "skipped": len(result.skipped),
    }

    if args.write:
        from kb.write import write_spec

        stats = write_spec(
            root=root, domain=args.domain, nodes=result.nodes, edges=result.edges, now=args.now
        )
        summary.update(stats)
        changed = stats["nodes_created"] + stats["nodes_updated"] + stats["edges_created"] + stats["edges_updated"]
    else:
        from kb.write import stamp_edges, stamp_nodes, _existing

        old_nodes, old_edges = _existing(root)
        _, nstats = stamp_nodes(result.nodes, old_nodes, args.now or "")
        _, estats = stamp_edges(result.edges, old_edges, args.now or "")
        summary.update(
            {
                "nodes_created": nstats["created"],
                "nodes_updated": nstats["updated"],
                "edges_created": estats["created"],
                "edges_updated": estats["updated"],
            }
        )
        changed = nstats["created"] + nstats["updated"] + estats["created"] + estats["updated"]

    envelope = build_envelope(
        command="build",
        items=[],
        checked=len(facts),
        degraded=degraded,
        root=str(root),
        scope={"domains": [args.domain]},
        strict=args.strict,
        timestamp=not args.no_timestamp,
        metrics=summary,
    )
    _emit(envelope, args.format, args.out)
    if args.check and changed:
        print(f"[build --check] 发现 {changed} 处差异，需要 --write", file=sys.stderr)
        return EXIT_FAIL
    return exit_code_for(envelope)


# ---------------------------------------------------------------------------
# reconcile
# ---------------------------------------------------------------------------
def cmd_reconcile(args) -> int:
    root = _root(args)
    spec = load_spec(root)
    policy = Policy.load(Path(args.policy) if args.policy else root / ".kb" / "policy.yaml")
    items: list[Violation] = []

    for node in spec.nodes:
        data = node.data
        refs = ((data.get("source") or {}).get("refs")) or []
        missing = False
        for ref in refs:
            if not isinstance(ref, dict):
                continue
            if ref.get("ref_kind") == "code" and ref.get("file"):
                path = Path(ref["file"])
                path = path if path.is_absolute() else root / path
                if not path.is_file():
                    missing = True
        if missing and data.get("status") != "deprecated":
            items.append(
                Violation(
                    code="ORPHAN",
                    message="源码文件已不存在，资产可退役",
                    subject_id=node.id,
                    path=node.path,
                    severity="warning",
                    blocking=False,
                )
            )

    covered = {e.data.get("to") for e in spec.edges if e.data.get("predicate") == "COVERS"}
    derived = {e.data.get("from") for e in spec.edges if e.data.get("predicate") == "DERIVED_FROM"}
    executed = {e.data.get("from") for e in spec.edges if e.data.get("predicate") == "EXECUTES"}
    for node in spec.nodes:
        node_type = node.data.get("type")
        if node_type == "requirement" and node.id not in covered:
            items.append(
                Violation(
                    code="UNLINKED",
                    message="需求无用例覆盖",
                    subject_id=node.id,
                    path=node.path,
                    severity="warning",
                    blocking=False,
                )
            )
        if node_type == "case" and node.id not in derived:
            items.append(
                Violation(
                    code="UNLINKED",
                    message="用例无需求来源（DERIVED_FROM 缺失）",
                    subject_id=node.id,
                    path=node.path,
                    severity="warning",
                    blocking=False,
                )
            )
        if node_type == "script" and node.id not in executed:
            items.append(
                Violation(
                    code="UNLINKED",
                    message="脚本未绑定用例（EXECUTES 缺失）",
                    subject_id=node.id,
                    path=node.path,
                    severity="warning",
                    blocking=False,
                )
            )

    items = policy.apply(items, today=date.today())
    metrics = {
        "orphan_count": sum(1 for i in items if i.code == "ORPHAN"),
        "unlinked_count": sum(1 for i in items if i.code == "UNLINKED"),
    }
    if args.write:
        from kb.reconcile import apply_fixes

        orphan_ids = {i.subject_id for i in items if i.code == "ORPHAN"}
        review_ids = {
            i.subject_id
            for i in items
            if i.code == "UNLINKED" and i.subject_id.startswith(("REQ-", "CASE-", "SCRIPT-"))
        }
        metrics["written"] = apply_fixes(root=root, spec=spec, orphan_ids=orphan_ids, review_ids=review_ids)
    envelope = build_envelope(
        command="reconcile",
        items=items,
        checked=len(spec.nodes),
        degraded=spec.degraded,
        root=str(root),
        scope={"domains": []},
        strict=args.strict,
        timestamp=not args.no_timestamp,
        metrics=metrics,
    )
    _emit(envelope, args.format, args.out)

    fail_on = {c.strip() for c in (args.fail_on or "").split(",") if c.strip()}
    if fail_on and any(i.code in fail_on for i in items):
        return EXIT_FAIL
    thresholds = policy.thresholds
    gate = bool((policy.raw.get("reconcile") or {}).get("fail_on_threshold", False))
    limit = thresholds.get("orphan_count_max")
    if gate and isinstance(limit, int) and metrics["orphan_count"] > limit:
        return EXIT_FAIL
    return EXIT_OK


# ---------------------------------------------------------------------------
# probe
# ---------------------------------------------------------------------------
def cmd_probe(args) -> int:
    from kb.probe import probe as run_probe, write_csv

    frontend = Path(args.frontend)
    if not frontend.is_dir():
        raise UsageError(f"--frontend 不存在: {frontend}")

    result = run_probe(frontend)
    summary = result.summary()
    out = Path(args.out)
    write_csv(result, out)

    print(f"candidates={summary['candidates']} stable={summary['stable']} gaps={summary['gaps']}", file=sys.stderr)
    print(
        f"P0={summary['P0']} P1={summary['P1']} P2={summary['P2']} -> {out}",
        file=sys.stderr,
    )
    for error in result.errors:
        print(f"[warn] {error}", file=sys.stderr)

    if args.format == "csv":
        for row in result.gaps[:20]:
            print(f"{row.urgency}	{row.page}	{row.line}	{row.tag}	{row.reason}	{row.suggested}")
    else:
        lines = ["# 定位契约缺口", "", f"- 候选 {summary['candidates']}，已稳定 {summary['stable']}，缺口 {summary['gaps']}", "",
                 "| 紧急度 | 页面 | 行 | 元素 | 原因 | 建议 testid |", "|---|---|---|---|---|---|"]
        for row in result.gaps:
            lines.append(f"| {row.urgency} | {row.page} | {row.line} | `{row.tag}` | {row.reason} | `{row.suggested}` |")
        print(chr(10).join(lines))

    if args.max_p0 is not None and summary["P0"] > args.max_p0:
        print(f"[gate] P0 缺口 {summary['P0']} > 上限 {args.max_p0}", file=sys.stderr)
        return EXIT_FAIL
    return EXIT_OK


# ---------------------------------------------------------------------------
# run
# ---------------------------------------------------------------------------
def _select_args(args) -> tuple[list[str], list[str]]:
    cases: list[str] = []
    if getattr(args, "case", None):
        cases.extend(args.case)
    events: list[str] = []
    if getattr(args, "event", None):
        events.extend(args.event)
    if getattr(args, "changed", False):
        base = args.base or "HEAD~1"
        changed = _changed_files(_root(args), base)
        # 脚本文件变更本身也是"改了什么"：命中 SCRIPT-* 节点，
        # 否则只改测试脚本时 --changed 会选空（真实踩过）
        changed.update(_scripts_touching(_root(args), changed))
        # 复用 impact 的选片逻辑：改了什么 -> 受影响节点 -> 相关 case
        spec = load_spec(_root(args))
        adj: dict[str, set[str]] = {}
        for edge in spec.edges:
            a, b = edge.data.get("from"), edge.data.get("to")
            adj.setdefault(a, set()).add(b)
            adj.setdefault(b, set()).add(a)
        seed = {n.id for n in spec.nodes if _evidence_files(n) & changed}
        visited = set(seed)
        frontier = set(seed)
        for _ in range(args.depth):
            nxt: set[str] = set()
            for node in frontier:
                nxt |= adj.get(node, set())
            frontier = nxt - visited
            visited |= frontier
        # 图遍历结果里如果有 SCRIPT-*，要顺 EXECUTES 边回溯到它的 CASE，
        # 否则"只改测试脚本"时选不中任何用例（R4 实测踩到）
        script_to_case = {
            str(e.data.get("from")): str(e.data.get("to"))
            for e in spec.edges
            if e.data.get("predicate") == "EXECUTES"
        }
        for nid in visited:
            if nid.startswith("CASE-"):
                cases.append(nid)
            elif nid.startswith("SCRIPT-") and nid in script_to_case:
                cases.append(script_to_case[nid])
        if not cases:
            print(f"[run] --changed 未命中任何 case（base={base}, 变更 {len(changed)} 文件）", file=sys.stderr)
    return sorted(set(cases)), sorted(set(events))


def _scripts_touching(root: Path, changed: set[str]) -> set[str]:
    """返回被变更文件命中的 script 的文件路径集合（与 evidence 同一口径，仅做兜底）。"""
    spec = load_spec(root)
    hits: set[str] = set()
    for node in spec.nodes:
        if node.data.get("type") != "script":
            continue
        path = (node.data.get("props") or {}).get("path")
        if path and str(path).replace("\\", "/") in changed:
            for ref in ((node.data.get("source") or {}).get("refs") or []):
                if ref.get("file"):
                    hits.add(str(ref["file"]).replace("\\", "/"))
    return hits


def _cmd_run_history(args, root: Path) -> int:
    """kb run --list / --diff：只读运行历史，不执行任何脚本。"""
    from kb.runner import diff_runs, load_runs, render_run_line, summarize_runs

    domain = args.domain
    runs = load_runs(root, domain)
    if not runs:
        print(f"[run] 没有运行记录（{root}/spec/runs/）", file=sys.stderr)
        if args.history_format == "json":
            print(json.dumps({"command": "run", "runs": [], "counts": {}}, ensure_ascii=False, indent=2))
        return EXIT_OK

    if getattr(args, "diff_runs", False):
        if len(runs) < 2:
            print("[run] 至少需要 2 次运行记录才能对比", file=sys.stderr)
            return EXIT_USAGE
        delta = diff_runs(runs[-2], runs[-1])
        delta["counts"].update({"summary": summarize_runs(runs)})
        if args.history_format == "json":
            print(json.dumps(delta, ensure_ascii=False, indent=2))
        else:
            print(f"对比 {delta['previous']} -> {delta['current']}")
            print(f"  结果: {delta['result']['before']} -> {delta['result']['after']}"
                  + ("  ⚠ 不稳定" if delta["unstable"] else ""))
            for key, item in delta["counts"].items():
                if key == "summary":
                    continue
                if item["before"] or item["after"]:
                    print(f"  {key:6s} {item['before']} -> {item['after']}  ({item['delta']:+d})")
        return EXIT_OK

    counts = summarize_runs(runs)
    if args.history_format == "json":
        print(json.dumps(
            {
                "command": "run",
                "count": len(runs),
                "counts": counts,
                "runs": [
                    {
                        "id": n.get("id"),
                        "result": (n.get("props") or {}).get("result"),
                        "started_at": (n.get("props") or {}).get("started_at"),
                        "duration_ms": (n.get("props") or {}).get("duration_ms"),
                    }
                    for n in runs
                ],
            },
            ensure_ascii=False,
            indent=2,
        ))
    else:
        print(f"共 {len(runs)} 次运行  " + "  ".join(f"{k}={v}" for k, v in counts.items() if v))
        for node in runs:
            print(render_run_line(node))
    return EXIT_OK

def cmd_run(args) -> int:
    from kb.runner import (
        EXIT_OK,
        Selection,
        aggregate,
        build_ran_as_edges,
        build_run_node,
        classify_pytest,
        evaluate_for_case,
        exit_code_for,
        render_failure_report,
        run_id,
        run_scripts,
        select,
        write_runs,
    )

    root = _root(args)

    # R5：运行历史（不执行，只读）
    if getattr(args, "list_runs", False) or getattr(args, "diff_runs", False):
        return _cmd_run_history(args, root)

    spec = load_spec(root)
    
    # R6：contract oracle 需要一份 OpenAPI 契约
    contract = None
    if getattr(args, "contract", None):
        from kb.contract import ContractError, load_contract
        try:
            contract = load_contract(Path(args.contract))
        except ContractError as exc:
            raise UsageError(str(exc)) from exc
    case_ids, event_ids = _select_args(args)
    if not case_ids and not event_ids:
        raise UsageError("至少要指定 --case / --event / --changed 之一")

    selection = select(spec, case_ids=case_ids, event_ids=event_ids)
    summary = selection.summary()

    if args.dry_run:
        payload = {
            "select": summary,
            "cases": [c.id for c in selection.cases],
            "scripts": sorted({s.id for s in selection.scripts}),
            "oracles": {k: [o.id for o in v] for k, v in selection.oracles.items()},
            "skipped": [{"id": cid, "reason": why} for cid, why in selection.skipped],
            "notes": selection.notes,
        }
        print(json.dumps(payload, ensure_ascii=False, indent=2))
        return EXIT_OK

    started_at = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    script_runs = run_scripts(selection.scripts, root=root, timeout=args.timeout)

    # 判定：把每个脚本的 pytest 结果作为 payload 传入 oracle
    oracle_results = []
    for run in script_runs:
        payload = {
            "script": run.script_id,
            "passed": run.ok,
            "summary": (run.report or {}).get("summary") or {},
            "tests": (run.report or {}).get("tests") or [],
        }
        for case in selection.cases:
            if any(s.id == run.script_id for s in selection.scripts):
                oracle_results.extend(
                    evaluate_for_case(
                        selection,
                        case.id,
                        payload,
                        evidence={"endpoint": run.path, "status": "ok" if run.ok else "failed"},
                        trace=[case.id],
                        contract=contract,
                    )
                )

    aggregate_result = aggregate(oracle_results, script_runs)
    result = aggregate_result["result"]
    duration_ms = sum(r.duration_ms for r in script_runs)

    domain = args.domain or next((c.data.get("domain") for c in selection.cases), "run")
    rid = args.run_id or run_id(str(domain))

    envelope = {
        "schema_version": "1.0",
        "command": "run",
        "status": {"pass": "pass", "fail": "fail", "error": "degraded", "skip": "pass"}.get(result, "fail"),
        "run_id": rid,
        "started_at": started_at,
        "duration_ms": duration_ms,
        "select": summary,
        "result": result,
        "counts": aggregate_result["counts"],
        "scripts": [
            {
                "id": run.script_id,
                "path": run.path,
                "result": classify_pytest(run.report, 0 if run.ok else 1),
                "duration_ms": run.duration_ms,
                "error": run.error,
            }
            for run in script_runs
        ],
        "oracles": [item.to_dict() for item in oracle_results],
        "skipped": [{"case": cid, "reason": why} for cid, why in selection.skipped],
    }
    if not args.no_timestamp:
        envelope["generated_at"] = started_at

    failures = render_failure_report(oracle_results)
    if failures:
        print(failures, file=sys.stderr)

    out = json.dumps(envelope, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(out + chr(10), encoding="utf-8")
    else:
        sys.stdout.write(out + chr(10))

    if not args.no_write:
        node = build_run_node(
            run=rid,
            domain=str(domain),
            result=result,
            started_at=started_at,
            duration_ms=duration_ms,
            env=args.env,
            commit=None,
            log_ref=str(Path(".kb") / "runs"),
            counts=aggregate_result["counts"],
            owner=args.owner or "kb",
        )
        edges = build_ran_as_edges(
            rid,
            selection.scripts,
            source_ref={"ref_kind": "code", "file": "kb/runner.py", "line": 1, "at": started_at},
        )
        path = write_runs(root, str(domain), [node], edges)
        print(f"[run] RUN 记录写入 {path}", file=sys.stderr)

    return exit_code_for(result)


# ---------------------------------------------------------------------------
# impact
# ---------------------------------------------------------------------------
def cmd_impact(args) -> int:
    root = _root(args)
    spec = load_spec(root)
    if args.files:
        changed = {str(f).replace("\\", "/") for f in args.files}
    else:
        base = args.base or "HEAD~1"
        head = args.head or "HEAD"
        out = _git(root, "diff", "--name-only", f"{base}...{head}")
        changed = {line.strip().replace("\\", "/") for line in out.splitlines() if line.strip()}

    adj: dict[str, set[str]] = {}
    for edge in spec.edges:
        a, b = edge.data.get("from"), edge.data.get("to")
        adj.setdefault(a, set()).add(b)
        adj.setdefault(b, set()).add(a)

    frontier = {n.id for n in spec.nodes if _evidence_files(n) & changed}
    visited = set(frontier)
    for _ in range(max(0, args.depth)):
        nxt: set[str] = set()
        for node in frontier:
            nxt |= adj.get(node, set())
        frontier = nxt - visited
        visited |= frontier

    items: list[Violation] = []
    for node in spec.nodes:
        if node.id not in visited:
            continue
        related = [
            n.id
            for n in spec.nodes
            if n.data.get("type") in {"case", "defect"} and node.id in adj.get(n.id, set())
        ]
        items.append(
            Violation(
                code="AFFECTED",
                message=f"受影响（{len(related)} 条关联用例/缺陷）"
                + (f": {', '.join(sorted(related)[:5])}" if related else ""),
                subject_type="node",
                subject_id=node.id,
                evidence=[{"file": f} for f in sorted(_evidence_files(node) & changed)][:5],
                severity="info",
                blocking=False,
            )
        )

    envelope = build_envelope(
        command="impact",
        items=items,
        checked=len(changed),
        degraded=spec.degraded,
        root=str(root),
        scope={"changed_only": True, "base": args.base, "head": args.head, "domains": []},
        strict=False,
        timestamp=not args.no_timestamp,
        metrics={"changed_files": len(changed), "affected_nodes": len(visited)},
    )
    _emit(envelope, args.format, args.out)
    return EXIT_OK


# ---------------------------------------------------------------------------
# generate
# ---------------------------------------------------------------------------
def cmd_generate(args) -> int:
    from kb.generate import generate_script, write_script, GENERATOR_VERSION

    root = _root(args)
    spec = load_spec(root)
    case_id = args.case

    try:
        result = generate_script(spec, case_id, domain=args.domain)
    except ValueError as exc:
        raise UsageError(str(exc)) from exc

    if args.write:
        # 1. 写脚本文件
        path = write_script(root, result)
        print(f"[generate] 脚本写入 {path}", file=sys.stderr)

        # 2. 写 SCRIPT 节点 + EXECUTES 边到 spec
        from kb.write import write_spec
        domain = args.domain or result.node.get("domain", "demo")
        stats = write_spec(
            root=root,
            domain=domain,
            nodes=[result.node],
            edges=[result.edge],
            now=None,
        )
        print(f"[generate] spec 写入: {stats}", file=sys.stderr)

    # 输出结果信封
    envelope = {
        "schema_version": "1.0",
        "command": "generate",
        "status": "pass",
        "script_id": result.script_id,
        "case_id": result.case_id,
        "path": result.path,
        "api": result.api_summary,
        "generator_version": GENERATOR_VERSION,
        "content": result.content if not args.write else None,
    }
    if not args.no_timestamp:
        from datetime import datetime, timezone
        envelope["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    print(json.dumps(envelope, ensure_ascii=False, indent=2))
    return EXIT_OK


# ---------------------------------------------------------------------------
# triage
# ---------------------------------------------------------------------------
def cmd_triage(args) -> int:
    from kb.triage import triage_failure, triage_from_file, render_triage_report, confirm_triage

    root = _root(args)

    # --confirm 模式：读 triage JSON，把 confirmed=true 的写入 spec
    if getattr(args, "confirm", None):
        triage_path = Path(args.confirm)
        if not triage_path.is_file():
            raise UsageError(f"triage 文件不存在: {triage_path}")
        if not getattr(args, "write", False):
            raise UsageError("--confirm 需要 --write 才能写入 spec")
        result = confirm_triage(triage_path, root, domain=args.domain)
        print(f"[triage] 确认 {result.confirmed_count} 个，跳过 {result.skipped_count} 个", file=sys.stderr)
        print(f"[triage] 写入 {result.written_nodes} 节点 + {result.written_edges} 边", file=sys.stderr)
        if result.defect_ids:
            print(f"[triage] DEF IDs: {', '.join(result.defect_ids)}", file=sys.stderr)
        envelope_out = {
            "schema_version": "1.0",
            "command": "triage",
            "status": "pass",
            "confirmed_count": result.confirmed_count,
            "skipped_count": result.skipped_count,
            "written_nodes": result.written_nodes,
            "written_edges": result.written_edges,
            "defect_ids": result.defect_ids,
        }
        print(json.dumps(envelope_out, ensure_ascii=False, indent=2))
        return EXIT_OK

    spec = load_spec(root)

    # 获取 run 信封
    envelope = None
    if args.run_file:
        run_path = Path(args.run_file)
        if not run_path.is_file():
            raise UsageError(f"run 文件不存在: {run_path}")
        envelope = json.loads(run_path.read_text(encoding="utf-8"))
    elif args.run_id:
        # 从 spec/runs/ 查找
        from kb.runner import load_runs
        domain = args.domain or "order"
        runs = load_runs(root, domain)
        run_node = None
        for n in runs:
            if n.get("id") == args.run_id:
                run_node = n
                break
        if run_node is None:
            raise UsageError(f"未找到 RUN: {args.run_id}")
        # 构造信封
        props = run_node.get("props") or {}
        envelope = {
            "run_id": run_node.get("id"),
            "result": props.get("result"),
            "oracles": [],
            "scripts": [],
        }
    else:
        raise UsageError("需要 --run-file 或 --run-id")

    candidates = triage_failure(envelope, spec, domain=args.domain)

    # 输出
    report_data = {
        "schema_version": "1.0",
        "command": "triage",
        "status": "pass" if candidates else "skip",
        "run_id": envelope.get("run_id"),
        "candidate_count": len(candidates),
        "candidates": [c.to_dict() for c in candidates],
        "note": "候选不自动入库。确认步骤：编辑此 JSON 把 confirmed 改为 true，然后执行 kb triage --confirm <此文件> --write",
    }
    if not args.no_timestamp:
        from datetime import datetime, timezone
        report_data["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    if args.format == "md":
        print(render_triage_report(candidates))
    else:
        print(json.dumps(report_data, ensure_ascii=False, indent=2))

    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(
            json.dumps(report_data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )

    if candidates:
        print(f"[triage] 产出 {len(candidates)} 个 DEF-* 候选（需人工确认）", file=sys.stderr)
    else:
        print("[triage] 无失败用例，不需要归因", file=sys.stderr)

    return EXIT_OK


# ---------------------------------------------------------------------------
# derive
# ---------------------------------------------------------------------------
def cmd_derive(args) -> int:
    from kb.derive import derive_cases, DERIVE_VERSION

    root = _root(args)
    spec = load_spec(root)
    req_id = args.from_req

    try:
        result = derive_cases(spec, req_id, domain=args.domain)
    except ValueError as exc:
        raise UsageError(str(exc)) from exc

    if args.write:
        from kb.write import write_spec
        domain = args.domain or result.domain
        stats = write_spec(
            root=root, domain=domain,
            nodes=result.nodes, edges=result.edges, now=None,
        )
        print(f"[derive] 写入 {stats.get('nodes_created', 0)} 节点 + {stats.get('edges_created', 0)} 边", file=sys.stderr)

    envelope = {
        "schema_version": "1.0",
        "command": "derive",
        "status": "pass",
        "req_id": req_id,
        "case_count": len(result.cases),
        "methodologies": result.methodologies_used,
        "cases": [
            {"case_id": c.case_id, "title": c.title, "methodology": c.methodology,
             "priority": c.priority, "kind": c.kind}
            for c in result.cases
        ],
        "notes": result.notes,
        "derive_version": DERIVE_VERSION,
    }
    if not args.no_timestamp:
        from datetime import datetime, timezone
        envelope["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    print(json.dumps(envelope, ensure_ascii=False, indent=2))
    return EXIT_OK


# ---------------------------------------------------------------------------
# write-oracle
# ---------------------------------------------------------------------------
def cmd_write_oracle(args) -> int:
    from kb.write_oracle import write_oracle, WRITE_ORACLE_VERSION

    root = _root(args)
    spec = load_spec(root)

    try:
        result = write_oracle(spec, args.case, domain=args.domain)
    except ValueError as exc:
        raise UsageError(str(exc)) from exc

    if args.write:
        from kb.write import write_spec
        domain = args.domain or result.domain
        stats = write_spec(
            root=root, domain=domain,
            nodes=result.nodes, edges=result.edges, now=None,
        )
        print(f"[write-oracle] 写入 {stats.get('nodes_created', 0)} 节点 + {stats.get('edges_created', 0)} 边", file=sys.stderr)

    envelope = {
        "schema_version": "1.0",
        "command": "write-oracle",
        "status": "pass",
        "case_id": args.case,
        "draft_count": len(result.drafts),
        "compiled_count": sum(1 for d in result.drafts if d.compiled),
        "drafts": [
            {"oracle_id": d.oracle_id, "expression": d.expression,
             "source": d.source_text, "compiled": d.compiled, "error": d.error}
            for d in result.drafts
        ],
        "notes": result.notes,
        "write_oracle_version": WRITE_ORACLE_VERSION,
    }
    if not args.no_timestamp:
        from datetime import datetime, timezone
        envelope["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    print(json.dumps(envelope, ensure_ascii=False, indent=2))
    return EXIT_OK


# ---------------------------------------------------------------------------
# parser
# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="kb", description=f"AssetKB · 资产层测试知识库 CLI v{__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    def add_common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--root", default=".", help="仓库根（默认 .）")
        p.add_argument("--format", choices=["json", "md"], default="json")
        p.add_argument("--out", help="报告写入文件（默认 stdout）")
        p.add_argument("--policy", help="policy 文件（默认 .kb/policy.yaml）")
        p.add_argument("--strict", action="store_true", help="warning/degraded 也阻断")
        p.add_argument("--no-timestamp", action="store_true", help="省略 generated_at，保证字节可 diff")

    p_check = sub.add_parser("check", help="一致性门禁")
    add_common(p_check)
    p_check.add_argument("--changed-only", action="store_true")
    p_check.add_argument("--base")
    p_check.add_argument("--no-drift", action="store_true")
    p_check.set_defaults(func=cmd_check)

    p_build = sub.add_parser("build", help="抽取事实并生成 spec")
    add_common(p_build)
    p_build.add_argument("--domain", required=True)
    p_build.add_argument("--openapi", nargs="*", default=[])
    p_build.add_argument("--backend")
    p_build.add_argument("--frontend")
    p_build.add_argument("--traffic", nargs="*", default=[])
    p_build.add_argument("--docs", nargs="*", default=[], help="需求文档（.md/.html/.docx）")
    p_build.add_argument("--owner")
    p_build.add_argument("--commit")
    p_build.add_argument("--now")
    p_build.add_argument("--write", action="store_true")
    p_build.add_argument("--check", action="store_true")
    p_build.set_defaults(func=cmd_build)

    p_rec = sub.add_parser("reconcile", help="对账 / 腐烂检测")
    add_common(p_rec)
    p_rec.add_argument("--write", action="store_true")
    p_rec.add_argument("--fail-on", help="逗号分隔的错误码，如 ORPHAN,UNLINKED")
    p_rec.set_defaults(func=cmd_reconcile)

    p_probe = sub.add_parser("probe", help="定位契约缺口探针（data-testid 补标清单）")
    p_probe.add_argument("--frontend", required=True, help="前端源码根，如 ./frontend")
    p_probe.add_argument("--out", default="reports/locator-gap.csv", help="输出 CSV 路径")
    p_probe.add_argument("--format", choices=["csv", "md"], default="csv")
    p_probe.add_argument("--max-p0", type=int, help="P0 缺口数超过该值则退出码 1（CI 门禁用）")
    p_probe.set_defaults(func=cmd_probe)

    p_run = sub.add_parser("run", help="执行并判定（选→跑→判）")
    add_common(p_run)
    p_run.add_argument("--case", nargs="*", help="按用例 ID 选")
    p_run.add_argument("--event", nargs="*", help="按业务事件 ID 选")
    p_run.add_argument("--changed", action="store_true", help="按 git 变更选（复用 impact）")
    p_run.add_argument("--base", help="--changed 的比较基线（默认 HEAD~1）")
    p_run.add_argument("--depth", type=int, default=2, help="--changed 的图遍历跳数")
    p_run.add_argument("--env", help="环境 ID，写进 RUN 节点")
    p_run.add_argument("--suite", help="按 tag 选（预留）")
    p_run.add_argument("--domain", help="RUN 节点所属域")
    p_run.add_argument("--run-id", dest="run_id", help="指定 RUN ID（默认自动生成）")
    p_run.add_argument("--owner")
    p_run.add_argument("--timeout", type=int, default=300)
    p_run.add_argument("--dry-run", action="store_true", help="只选不跑")
    p_run.add_argument("--no-write", action="store_true", help="不写 spec/runs/")
    p_run.add_argument("--list", dest="list_runs", action="store_true", help="列出运行历史（不执行）")
    p_run.add_argument("--diff", dest="diff_runs", action="store_true", help="对比最近两次运行（不执行）")
    p_run.add_argument("--history-format", dest="history_format", choices=["text", "json"], default="text", help="历史输出格式（--list/--diff）")
    p_run.add_argument("--contract", help="OpenAPI 文件路径（contract 类型 oracle 需要）")
    p_run.set_defaults(func=cmd_run)

    p_imp = sub.add_parser("impact", help="变更影响面")
    add_common(p_imp)
    p_imp.add_argument("--base")
    p_imp.add_argument("--head", default="HEAD")
    p_imp.add_argument("--files", nargs="*")
    p_imp.add_argument("--depth", type=int, default=2)
    p_imp.set_defaults(func=cmd_impact)

    p_gen = sub.add_parser("generate", help="从 CASE + API 生成 pytest 脚本")
    add_common(p_gen)
    p_gen.add_argument("--case", required=True, help="用例 ID")
    p_gen.add_argument("--domain", help="脚本所属域")
    p_gen.add_argument("--write", action="store_true", help="写入脚本文件 + spec")
    p_gen.set_defaults(func=cmd_generate)

    p_tri = sub.add_parser("triage", help="从 kb run 失败结果产出 DEF-* 候选")
    add_common(p_tri)
    p_tri.add_argument("--run-file", help="kb run 的 JSON 输出文件")
    p_tri.add_argument("--run-id", help="从 spec/runs/ 查找的 RUN ID")
    p_tri.add_argument("--domain", help="缺陷所属域")
    p_tri.add_argument("--confirm", help="确认入库：读取 triage JSON，把 confirmed=true 的候选写入 spec")
    p_tri.add_argument("--write", action="store_true", help="与 --confirm 配合，实际写入 spec")
    p_tri.set_defaults(func=cmd_triage)

    p_der = sub.add_parser("derive", help="从 REQ 推导测试用例（图结构驱动 11 种方法论）")
    add_common(p_der)
    p_der.add_argument("--from", dest="from_req", required=True, help="需求 ID（REQ-*）")
    p_der.add_argument("--domain", help="用例所属域")
    p_der.add_argument("--write", action="store_true", help="写入 spec")
    p_der.set_defaults(func=cmd_derive)

    p_wo = sub.add_parser("write-oracle", help="从 CASE expected 生成 assert oracle")
    add_common(p_wo)
    p_wo.add_argument("--case", required=True, help="用例 ID")
    p_wo.add_argument("--domain", help="oracle 所属域")
    p_wo.add_argument("--write", action="store_true", help="写入 spec")
    p_wo.set_defaults(func=cmd_write_oracle)

    return parser


def main(argv: list[str] | None = None) -> int:
    _reconfigure_streams()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except UsageError as exc:
        print(f"[usage] {exc}", file=sys.stderr)
        return EXIT_USAGE
    except FileNotFoundError as exc:
        print(f"[error] {exc}", file=sys.stderr)
        return EXIT_INTERNAL
    except Exception as exc:  # noqa: BLE001 - CLI 兜底，保证退出码语义
        import traceback

        traceback.print_exc(file=sys.stderr)
        print(f"[internal] {exc}", file=sys.stderr)
        return EXIT_INTERNAL


if __name__ == "__main__":
    raise SystemExit(main())
