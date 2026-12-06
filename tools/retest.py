#!/usr/bin/env python3
"""真实仓复测工具：金标准解析、50 条分层抽样、人工对账打分。

用法:
    py -3 tools/retest.py gold   --repo F:/AI_Pro_04 --out reports/retest/AI_Pro_04
    py -3 tools/retest.py sample --repo F:/AI_Pro_04 --out reports/retest/AI_Pro_04 --seed 20260607
    py -3 tools/retest.py score  --out reports/retest/AI_Pro_04

设计约束:
  - 只读真实仓；所有产物写 workspace。
  - 同 seed 两次 sample：CSV 除判定列外字节一致。
  - 金标准解析**不复用适配器代码**（独立实现），避免误差相关。
"""
from __future__ import annotations

import argparse
import csv
import json
import math
import random
import re
import sys
# 跨平台换行计数常量（避免在源码里直接写换行字符串，易被转义破坏）
NEWLINE = chr(10)

from datetime import date
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

VERDICTS = ("TP", "FP", "PARTIAL", "FN", "UNKNOWN")
CSV_FIELDS = [
    "sample_id",
    "kind",
    "predicted",
    "gold",
    "evidence",
    "verdict",
    "correct_value",
    "note",
    "recheck",
]

# 50 = 16 金标准 api + 最多 4 条"契约外预测"(FP 证据) + 4 路由 + 8 DTO 字段
#      + 6 状态 + 4 守卫 + 6 调用 + 2 定位器
QUOTA = {
    "api_route": 20,
    "ui_route": 4,
    "dto_field": 8,
    "state": 6,
    "guard": 4,
    "ui_call": 6,
    "locator": 2,
}
RESERVE_ORDER = ["dto_field", "state", "ui_call", "api_route", "locator"]


# ---------------------------------------------------------------------------
# 独立金标准解析（不复用 kb.adapters）
# ---------------------------------------------------------------------------
# 路径后面常跟中文注解（如 "### POST /api/loans（借书）"），只取合法路径字符
_API_HEAD = re.compile(r"^###\s+(GET|POST|PUT|PATCH|DELETE)\s+(/[A-Za-z0-9_\-{}/.]*)", re.M)
_ROUTE_PATH = re.compile(r"path:\s*'([^']+)'")
_ROUTE_IMPORT = re.compile(r"component:\s*\(\)\s*=>\s*import\('([^']+)'\)")
_DTO_CLASS = re.compile(r"^\s*public\s+class\s+(\w+(?:Request|Response|Dto|DTO))\b", re.M)
_ENUM_HEAD = re.compile(r"^\s*public\s+enum\s+(\w+)\s*\{", re.M)
_FIELD_LINE = re.compile(r"^\s*private\s+([\w<>\[\].]+)\s+(\w+)\s*;")
_HTTP_CALL = re.compile(r"http\.(get|post|put|patch|delete)\(\s*([^)]*)\)")
_TEMPLATE = re.compile(r"\$\{[^}]*\}")
_RULE_ROW = re.compile(r"^\|\s*\*\*R(\d+)\*\*\s*\|(.+)$", re.M)


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def _brace_block(text: str, open_index: int) -> int:
    depth, i = 0, open_index
    while i < len(text):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    return len(text) - 1


def parse_api_md(repo: Path) -> list[dict]:
    text = _read(repo / "docs" / "API.md")
    out = []
    for index, match in enumerate(_API_HEAD.finditer(text), start=1):
        out.append(
            {
                "id": f"API-{index:02d}",
                "method": match.group(1),
                "path": match.group(2),
                "source": f"docs/API.md:{text[: match.start()].count(chr(10)) + 1}",
            }
        )
    return out


def parse_routes(repo: Path) -> list[dict]:
    text = _read(repo / "frontend" / "src" / "router" / "index.js")
    out = []
    for index, match in enumerate(_ROUTE_PATH.finditer(text), start=1):
        path = match.group(1)
        tail = text[match.end() : match.end() + 400]
        component = _ROUTE_IMPORT.search(tail)
        out.append(
            {
                "id": f"ROUTE-{index:02d}",
                "path": path,
                "component": Path(component.group(1)).stem if component else "?",
                "source": f"src/router/index.js:{text[: match.start()].count(chr(10)) + 1}",
            }
        )
    return out


def parse_dtos(repo: Path) -> dict[str, dict]:
    """行扫描实现（与适配器的正则风格不同，降低误差相关性）。"""
    dtos: dict[str, dict] = {}
    for path in sorted((repo / "backend" / "src").rglob("*.java")):
        text = _read(path)
        for match in _DTO_CLASS.finditer(text):
            name = match.group(1)
            open_index = text.find("{", match.end())
            if open_index < 0:
                continue
            end = _brace_block(text, open_index)
            body_start = open_index + 1
            body = text[body_start:end]
            # 行号算法（踩过的坑）：
            #   不要用“基准行 + 相对行号”，`{` 后紧跟换行时 splitlines() 会吞掉一行，导致 ±1 偏差；
            #   直接用“字符偏移 -> 行号”一次算完：text[:field_char].count("\n") + 1。
            fields = []
            cursor = 0
            for line in body.splitlines(keepends=True):
                field = _FIELD_LINE.match(line)
                if field:
                    # +1：cursor 指向字段行首，count(NEWLINE) 得到“之前已结束的行数”，+1 才是当前行号
                    field_line = text[: body_start + cursor].count(NEWLINE) + 1
                    assert field.group(2) in line, "行号定位自查失败"
                    fields.append(
                        {
                            "name": field.group(2),
                            "type": field.group(1),
                            "line": field_line,
                        }
                    )
                cursor += len(line)
            dtos[name] = {
                "fields": fields,
                "file": path.relative_to(repo).as_posix(),
                "line": text[: match.start()].count("\n") + 1,
            }
    return dtos


def parse_enums(repo: Path) -> dict[str, dict]:
    enums: dict[str, dict] = {}
    for path in sorted((repo / "backend" / "src").rglob("*.java")):
        text = _read(path)
        for match in _ENUM_HEAD.finditer(text):
            name = match.group(1)
            open_index = text.find("{", match.end() - 1)
            end = _brace_block(text, open_index)
            body = text[open_index + 1 : end].split(";", 1)[0]
            values = [
                value
                for value in re.findall(r"^\s*([A-Z][A-Z0-9_]*)\s*(?:\(|,|$)", body, re.M)
            ]
            enums[name] = {
                "values": list(dict.fromkeys(values)),
                "file": path.relative_to(repo).as_posix(),
                "line": text[: match.start()].count("\n") + 1,
            }
    return enums


def parse_rules(repo: Path) -> list[dict]:
    path = repo / "docs" / "DOMAIN_RULES.md"
    if not path.is_file():
        return []
    text = _read(path)
    out = []
    for match in _RULE_ROW.finditer(text):
        cells = [cell.strip() for cell in match.group(2).split("|")]
        out.append(
            {
                "id": f"R{match.group(1)}",
                "rule": cells[0],
                "impl": cells[1] if len(cells) > 1 else "",
                "line": text[: match.start()].count("\n") + 1,
            }
        )
    return out


def parse_frontend_calls(repo: Path) -> list[dict]:
    """独立解析 src/api/*.js 里的 http 调用（不复用适配器）。"""
    calls: list[dict] = []
    api_dir = repo / "frontend" / "src" / "api"
    if not api_dir.is_dir():
        return calls
    for path in sorted(api_dir.glob("*.js")):
        text = _read(path)
        for match in _HTTP_CALL.finditer(text):
            raw = match.group(2).strip().rstrip(",")
            url = _TEMPLATE.sub("{id}", raw.strip().strip("'\"`").split(",")[0].strip().strip("'\"`"))
            if not url.startswith("/"):
                continue
            calls.append(
                {
                    "method": match.group(1).upper(),
                    "url": url,
                    "file": path.relative_to(repo).as_posix(),
                    "line": text[: match.start()].count("\n") + 1,
                }
            )
    return calls


def build_gold(repo: Path) -> dict:
    return {
        "generated_from": str(repo),
        "api": parse_api_md(repo),
        "routes": parse_routes(repo),
        "dtos": parse_dtos(repo),
        "enums": parse_enums(repo),
        "rules": parse_rules(repo),
        "frontend_calls": parse_frontend_calls(repo),
    }


# ---------------------------------------------------------------------------
# gold
# ---------------------------------------------------------------------------
def cmd_gold(args) -> int:
    repo, out = Path(args.repo), Path(args.out)
    (out / "gold").mkdir(parents=True, exist_ok=True)
    gold = build_gold(repo)

    api_md = ["# 金标准：接口（解析自 docs/API.md）", ""]
    api_md += [f"- `{item['method']} {item['path']}` — {item['source']}" for item in gold["api"]]
    (out / "gold" / "api.md").write_text("\n".join(api_md) + "\n", encoding="utf-8")

    route_md = ["# 金标准：前端路由（解析自 src/router/index.js）", ""]
    route_md += [f"- `{item['path']}` → `{item['component']}` — {item['source']}" for item in gold["routes"]]
    (out / "gold" / "routes.md").write_text("\n".join(route_md) + "\n", encoding="utf-8")

    (out / "gold" / "gold.json").write_text(
        json.dumps(gold, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(
        f"gold: api={len(gold['api'])} routes={len(gold['routes'])} "
        f"dtos={len(gold['dtos'])} enums={len(gold['enums'])} "
        f"rules={len(gold['rules'])} calls={len(gold['frontend_calls'])}"
    )
    return 0


# ---------------------------------------------------------------------------
# sample
# ---------------------------------------------------------------------------
def _load_adapter_facts(repo: Path) -> dict:
    from kb.adapters.spring import SpringAdapter
    from kb.adapters.vue import VueAdapter

    options = {"repo_root": str(repo), "commit": "retest"}
    spring = SpringAdapter().extract({**options, "root": repo / "backend"})
    vue = VueAdapter().extract({**options, "root": repo / "frontend"})
    return {"spring": spring, "vue": vue}


def _line_of(path: Path, needle: str, default: int = 1) -> int:
    """返回 needle 首次出现的行号；找不到时回退 default。"""
    if not path.is_file():
        return default
    try:
        for offset, text in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if needle in text:
                return offset
    except (OSError, UnicodeDecodeError):
        return default
    return default


def _row(sample_id: str, kind: str, predicted: str, gold: str, evidence: str) -> dict:
    return {
        "sample_id": sample_id,
        "kind": kind,
        "predicted": predicted,
        "gold": gold,
        "evidence": evidence,
        "verdict": "",
        "correct_value": "",
        "note": "",
        "recheck": "",
    }


def build_rows(repo: Path, gold: dict, facts: dict, seed: int) -> tuple[list[dict], dict]:
    spring, vue = facts["spring"]["facts"], facts["vue"]["facts"]
    rng = random.Random(seed)

    api_pred = {
        (fact["attrs"]["method"].upper(), fact["attrs"]["path"]): fact
        for fact in spring
        if fact["kind"] == "http_route"
    }
    api_gold = {(item["method"], item["path"]): item for item in gold["api"]}

    rows: list[dict] = []
    seen: set[tuple[str, str]] = set()

    # 1) api：每个金标准一行（含 MISSING），再补预测多出来的
    for index, item in enumerate(gold["api"], start=1):
        key = (item["method"], item["path"])
        seen.add(key)
        fact = api_pred.get(key)
        if fact:
            ref = fact["evidence"][0]
            predicted = f"{item['method']} {item['path']}"
            evidence = f"{ref['file']}:{ref['line']}"
        else:
            predicted = "<MISSING>"
            evidence = f"{item['source']} (金标准有、适配器无)"
        rows.append(_row(f"API-{index:02d}", "api_route", predicted, f"{item['method']} {item['path']}", evidence))

    extra_api = [
        key for key in api_pred if key not in api_gold
    ]
    extra_api.sort()
    for offset, key in enumerate(extra_api[:2], start=1):
        fact = api_pred[key]
        ref = fact["evidence"][0]
        rows.append(
            _row(
                f"API-X{offset:02d}",
                "api_route",
                f"{key[0]} {key[1]}",
                "<NOT-IN-CONTRACT>",
                f"{ref['file']}:{ref['line']}",
            )
        )

    # 2) 前端路由
    route_pred = {fact["attrs"]["path"]: fact for fact in vue if fact["kind"] == "ui_route"}
    for index, item in enumerate(gold["routes"], start=1):
        fact = route_pred.get(item["path"])
        if fact:
            ref = fact["evidence"][0]
            rows.append(
                _row(
                    f"ROUTE-{index:02d}",
                    "ui_route",
                    item["path"],
                    item["path"],
                    f"{ref['file']}:{ref['line']}",
                )
            )
        else:
            rows.append(_row(f"ROUTE-{index:02d}", "ui_route", "<MISSING>", item["path"], item["source"]))

    # 3) DTO 字段：确定性选 3 个 DTO，逐字段对账
    dto_pred: dict[str, dict[str, dict]] = {}
    for fact in spring:
        if fact["kind"] != "schema_def":
            continue
        name = fact["attrs"]["name"]
        for field in fact["attrs"].get("fields") or []:
            dto_pred.setdefault(name, {})[field["name"]] = field

    dto_names = sorted(gold["dtos"])
    chosen = rng.sample(dto_names, k=min(3, len(dto_names))) if dto_names else []
    dto_rows: list[dict] = []
    for name in chosen:
        gold_dto = gold["dtos"][name]
        pred_fields = dto_pred.get(name, {})
        for field in gold_dto["fields"]:
            predicted = pred_fields.get(field["name"])
            evidence = f"{gold_dto['file']}:{field['line']}"
            dto_rows.append(
                _row(
                    f"DTO-{name}-{field['name']}",
                    "dto_field",
                    f"{name}.{field['name']}: {predicted['type']}" if predicted else "<MISSING>",
                    f"{name}.{field['name']}: {field['type']}",
                    evidence,
                )
            )
    rows.extend(dto_rows)

    # 4) 枚举 / 状态
    enum_pred = {fact["attrs"]["enum"]: fact for fact in spring if fact["kind"] == "state_enum"}
    state_rows: list[dict] = []
    for name in sorted(gold["enums"]):
        gold_enum = gold["enums"][name]
        fact = enum_pred.get(name)
        predicted = ", ".join(fact["attrs"]["values"]) if fact else "<MISSING>"
        evidence = f"{gold_enum['file']}:{gold_enum['line']}"
        state_rows.append(
            _row(
                f"STATE-{name}",
                "state",
                predicted,
                ", ".join(gold_enum["values"]),
                evidence,
            )
        )
    transition_preds = [
        fact for fact in spring if fact["kind"] == "state_enum" and fact["attrs"].get("transitions")
    ]
    # 证据必须可定位：优先用预测事实的真实证据行；没有则回退到枚举声明行
    if transition_preds:
        trans_ref = transition_preds[0]["evidence"][0]
        trans_evidence = f"{trans_ref['file']}:{trans_ref['line']}"
    else:
        first_enum = next(iter(sorted(gold["enums"].values(), key=lambda e: e["file"])), None)
        trans_evidence = f"{first_enum['file']}:{first_enum['line']}" if first_enum else "docs/DOMAIN_RULES.md:1"
    state_rows.append(
        _row(
            "STATE-TRANS-01",
            "state",
            " | ".join(
                f"{t['from']}->{t['to']}"
                for fact in transition_preds
                for t in fact["attrs"]["transitions"]
            )
            or "<none>",
            "<由 docs/DOMAIN_RULES.md 状态机推断>",
            trans_evidence,
        )
    )
    loan_service = repo / "backend/src/main/java/com/example/library/service/LoanService.java"
    return_transitions = "BORROWED->RETURNED（LoanService.returnBook）"
    state_rows.append(
        _row(
            "STATE-TRANS-02",
            "state",
            "<none>",
            return_transitions,
            f"backend/src/main/java/com/example/library/service/LoanService.java:{_line_of(loan_service, 'setStatus(LoanStatus.RETURNED)')}",
        )
    )
    rows.extend(state_rows)

    # 5) 守卫：金标准来自 DOMAIN_RULES（R3/R5/R8），预测来自 guard facts
    guard_facts = [fact for fact in spring if fact["kind"] == "guard"]
    loan_service = repo / "backend/src/main/java/com/example/library/service/LoanService.java"
    rules_by_id = {item["id"]: item for item in (gold.get("rules") or [])}

    def _rule_line(rule_id: str) -> int:
        item = rules_by_id.get(rule_id) or {}
        return int(item.get("line") or 1)

    def _find_line(path: Path, needle: str, default: int = 1) -> int:
        if not path.is_file():
            return default
        for offset, row_text in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
            if needle in row_text:
                return offset
        return default

    guard_expectations = [
        ("GUARD-R3", "SUSPENDED 会员不能借书（借书前校验）", "docs/DOMAIN_RULES.md", _rule_line("R3")),
        ("GUARD-R8", "单笔罚款>=10 元 → 归还后会员置 SUSPENDED", "docs/DOMAIN_RULES.md", _rule_line("R8")),
        (
            "GUARD-AUTH",
            "<未在代码中发现 @PreAuthorize>",
            "backend/src/main/java/com/example/library/controller/MemberController.java",
            1,
        ),
        ("GUARD-DUP", "同一会员同一本书不可重复在借（R5）", "docs/DOMAIN_RULES.md", _rule_line("R5")),
    ]
    for index, (sample_id, expectation, evidence_file, evidence_line) in enumerate(
        guard_expectations, start=1
    ):
        predicted = ""
        evidence = f"{evidence_file}:{evidence_line}"
        if index <= len(guard_facts):
            fact = guard_facts[index - 1]
            predicted = fact["attrs"].get("expression", "")
            ref = fact["evidence"][0]
            evidence = f"{ref['file']}:{ref['line']}"
        elif evidence_file.startswith("backend/") and not (repo / evidence_file).is_file():
            evidence = (
                "backend/src/main/java/com/example/library/service/LoanService.java:"
                f"{_find_line(loan_service, 'SUSPENDED')}"
            )
        rows.append(_row(sample_id, "guard", predicted or "<none>", expectation, evidence))

    # 6) 前端调用：金标准来自 src/api/*.js，预测来自 ui_call
    call_pred = {(fact["attrs"]["method"], fact["attrs"]["url"]): fact for fact in vue if fact["kind"] == "ui_call"}
    calls = gold["frontend_calls"]
    picked = calls if len(calls) <= 6 else rng.sample(calls, 6)
    for index, call in enumerate(sorted(picked, key=lambda c: (c["url"], c["method"])), start=1):
        fact = call_pred.get((call["method"], call["url"]))
        predicted = f"{call['method']} {call['url']}" if fact else "<MISSING>"
        evidence = f"{call['file']}:{call['line']}"
        rows.append(_row(f"CALL-{index:02d}", "ui_call", predicted, f"{call['method']} {call['url']}", evidence))

    # 7) 定位器：确认为"契约缺失"
    locators = [fact for fact in vue if fact["kind"] == "ui_locator"]
    views = sorted((repo / "frontend/src/views").glob("*.vue"))
    for index in range(2):
        fact = locators[index] if index < len(locators) else None
        predicted = fact["attrs"]["selector"] if fact else "<none>"
        if fact:
            evidence = f"{fact['evidence'][0]['file']}:{fact['evidence'][0]['line']}"
        elif views:
            # 证据指向真实视图文件，用于人工确认"确实没有 testid"
            evidence = f"{views[index % len(views)].relative_to(repo).as_posix()}:1"
        else:
            evidence = "frontend/src/views/index.vue:1"
        rows.append(_row(f"LOC-{index + 1:02d}", "locator", predicted, "views 是否提供稳定定位契约", evidence))

    # 8) 配额裁剪 / 补齐（总数恒为 50）
    trimmed = _apply_quota(rows)
    _preseed(trimmed)
    kept = _count_by_kind(trimmed)
    meta = {
        "seed": seed,
        "repo": str(repo),
        "generated_at": date.today().isoformat(),
        "scope": {
            "api_route": len(gold["api"]),
            "ui_route": len(gold["routes"]),
            "dto_field": kept.get("dto_field", 0),
            "state": kept.get("state", 0),
            "guard": kept.get("guard", 0),
            "ui_call": kept.get("ui_call", 0),
            "locator": kept.get("locator", 0),
        },
        "extra_api_not_sampled": max(0, len(extra_api) - 4),
        "counts": kept,
        "fact_counts": {
            "spring": _count_by_kind(spring),
            "vue": _count_by_kind(vue),
        },
    }
    return trimmed, meta


AUTO_VERDICT = {
    "<MISSING>": ("FN", "auto: 金标准有、抽取无"),
    "<NOT-IN-CONTRACT>": ("FP", "auto: 契约无、抽取有"),
}


def _preseed(rows: list[dict]) -> None:
    """只填"由契约定义即可确定"的两类，其余留给人工。"""
    for row in rows:
        if row["verdict"]:
            continue
        auto = AUTO_VERDICT.get(row["predicted"])
        if auto:
            row["verdict"], row["note"] = auto


def _count_by_kind(items: list[dict]) -> dict[str, int]:
    out: dict[str, int] = {}
    for item in items:
        key = item.get("kind")
        out[key] = out.get(key, 0) + 1
    return dict(sorted(out.items()))


def _apply_quota(rows: list[dict]) -> list[dict]:
    grouped: dict[str, list[dict]] = {}
    for row in rows:
        grouped.setdefault(row["kind"], []).append(row)
    kept: list[dict] = []
    for kind, items in grouped.items():
        quota = QUOTA.get(kind, len(items))
        kept.extend(items[:quota])
    total = sum(QUOTA.values())
    if len(kept) < total:
        short = total - len(kept)
        for kind in RESERVE_ORDER:
            if short <= 0:
                break
            extra = grouped.get(kind, [])[QUOTA.get(kind, 0) :][:short]
            if extra:
                kept.extend(extra)
                short -= len(extra)
    kept = kept[:total]
    order = {key: index for index, key in enumerate(QUOTA)}
    kept.sort(key=lambda row: (order.get(row["kind"], 99), row["sample_id"]))
    for index, row in enumerate(kept, start=1):
        row["recheck"] = "yes" if index % 5 == 0 else ""
    return kept


def cmd_sample(args) -> int:
    repo, out = Path(args.repo), Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    gold_path = out / "gold" / "gold.json"
    if not gold_path.is_file():
        print("先跑 `retest.py gold`", file=sys.stderr)
        return 2
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    facts = _load_adapter_facts(repo)
    rows, meta = build_rows(repo, gold, facts, args.seed)

    csv_path = out / "samples.csv"
    # 文件被 Excel 占用时不静默失败，也不覆盖用户已填的判定：改写到新文件并提示
    try:
        handle = csv_path.open("w", encoding="utf-8-sig", newline="")
    except PermissionError:
        csv_path = out / "samples.new.csv"
        print(
            f"[warn] {out / 'samples.csv'} 被占用（可能在 Excel 中打开），改写 {csv_path.name}；"
            "关闭后将新文件重命名为 samples.csv",
            file=sys.stderr,
        )
        handle = csv_path.open("w", encoding="utf-8-sig", newline="")
    with handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    (out / "samples.meta.json").write_text(
        json.dumps(meta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    print(f"samples: {len(rows)} 条 -> {csv_path}")
    for kind, count in meta["counts"].items():
        print(f"  {kind:10s} {count}")
    print("fact_counts:", json.dumps(meta["fact_counts"], ensure_ascii=False))
    return 0


# ---------------------------------------------------------------------------
# score
# ---------------------------------------------------------------------------
def wilson(tp: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (0.0, 0.0)
    p = tp / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    margin = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / denom
    return (max(0.0, centre - margin), min(1.0, centre + margin))


def cmd_score(args) -> int:
    out = Path(args.out)
    csv_path = out / "samples.csv"
    meta_path = out / "samples.meta.json"
    if not csv_path.is_file():
        print("找不到 samples.csv", file=sys.stderr)
        return 2
    rows = list(csv.DictReader(csv_path.open(encoding="utf-8-sig")))
    meta = json.loads(meta_path.read_text(encoding="utf-8")) if meta_path.is_file() else {}

    bad = [row["sample_id"] for row in rows if row["verdict"].strip() not in ("", *VERDICTS)]
    if bad:
        print(f"非法判定值: {bad}", file=sys.stderr)
        return 2

    judged = [row for row in rows if row["verdict"].strip()]
    pending = len(rows) - len(judged)

    kinds = sorted({row["kind"] for row in rows})
    scope = _derive_scope(rows, meta)
    lines = ["# AI_Pro_04 复测报告", ""]
    if pending:
        lines += [f"> **待人工对账**：{pending}/{len(rows)} 条尚未判定。以下指标仅基于已判样本。", ""]
    unknown_total = sum(1 for row in rows if row["verdict"] == "UNKNOWN")
    lines += [
        f"- 样本总数：{len(rows)}　已判：{len(judged)}　UNKNOWN：{unknown_total}"
        f"（{unknown_total / len(rows):.0%}，不进 precision/recall 分母）",
        "- precision = TP / (TP + FP + PARTIAL)；PARTIAL 不算 TP",
        f"- recall 分母（gold scope）：" + "，".join(f"{k}={v}" for k, v in sorted(scope.items())),
        "",
        "| kind | TP | FP | PARTIAL | FN | UNKNOWN | precision | recall | precision 95% CI |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    overall_tp = overall_n = 0
    for kind in kinds:
        subset = [row for row in judged if row["kind"] == kind]
        if not subset:
            lines.append(f"| {kind} | — | — | — | — | — | n/a | n/a | — |")
            continue
        tp = sum(1 for row in subset if row["verdict"] == "TP")
        fp = sum(1 for row in subset if row["verdict"] == "FP")
        partial = sum(1 for row in subset if row["verdict"] == "PARTIAL")
        fn = sum(1 for row in subset if row["verdict"] == "FN")
        unknown = sum(1 for row in subset if row["verdict"] == "UNKNOWN")
        n_pred = tp + fp + partial
        precision = tp / n_pred if n_pred else None
        recall_denom = scope.get(kind) or (tp + fn)
        recall = tp / recall_denom if recall_denom else 0.0
        low, high = wilson(tp, n_pred) if n_pred else (0.0, 0.0)
        overall_tp += tp
        overall_n += n_pred
        precision_text = f"{precision:.2f}" if precision is not None else "n/a"
        lines.append(
            f"| {kind} | {tp} | {fp} | {partial} | {fn} | {unknown} | "
            f"{precision_text} | {recall:.2f} | [{low:.2f}, {high:.2f}] |"
        )
    overall_precision = overall_tp / overall_n if overall_n else None
    low, high = wilson(overall_tp, overall_n) if overall_n else (0.0, 0.0)
    lines += [
        "",
        (
            f"**总体 precision**: {overall_precision:.2f}  （95% CI [{low:.2f}, {high:.2f}]，n={overall_n}）"
            if overall_precision is not None
            else f"**总体 precision**: n/a（已判预测数 n=0）"
        ),
        "",
        "## 门槛判定",
        "",
        "| 门槛 | 目标 | 实际 | 结论 |",
        "|---|---|---|---|",
    ]
    for kind, target, actual in _gate_rows(judged, meta, scope):
        if actual is None:
            lines.append(f"| {kind} | {target:.2f} | — | 待判 |")
            continue
        state = "通过" if actual >= target else "未通过"
        lines.append(f"| {kind} | {target:.2f} | {actual:.2f} | {state} |")
    report = "\n".join(lines) + "\n"
    (out / "REPORT.md").write_text(report, encoding="utf-8")
    print(report)
    return 0


def _derive_scope(rows: list[dict], meta: dict) -> dict[str, int]:
    """推导每个 kind 的金标准总数。

    api_route / ui_route：以样本中"金标准条目"计（排除 <NOT-IN-CONTRACT> 这类契约外预测），
    其余 kind：以样本行数计（DTO 只抽样了 3 个 DTO，不能拿全仓字段数当分母）。
    """
    scope: dict[str, int] = {}
    for kind in {row["kind"] for row in rows}:
        subset = [row for row in rows if row["kind"] == kind]
        if kind in {"api_route", "ui_route"}:
            scope[kind] = sum(1 for row in subset if not str(row["gold"]).startswith("<"))
        else:
            scope[kind] = len(subset)
    return scope


def _gate_rows(
    judged: list[dict], meta: dict, scope: dict[str, int] | None = None
) -> list[tuple[str, float, float | None]]:
    scope = scope or _derive_scope(judged, meta)
    out = []
    for kind, target in (("api_route", 1.0), ("ui_route", 1.0), ("ui_call", 0.75)):
        subset = [row for row in judged if row["kind"] == kind]
        tp = sum(1 for row in subset if row["verdict"] == "TP")
        denom = scope.get(kind) or (tp + sum(1 for row in subset if row["verdict"] == "FN"))
        out.append((f"{kind} recall", target, tp / denom if denom else None))
    for kind in ("api_route", "dto_field", "state", "guard", "ui_call"):
        subset = [row for row in judged if row["kind"] == kind]
        tp = sum(1 for row in subset if row["verdict"] == "TP")
        n = tp + sum(1 for row in subset if row["verdict"] in {"FP", "PARTIAL"})
        out.append((f"{kind} precision", 0.90, (tp / n) if n else None))
    return out


# ---------------------------------------------------------------------------
def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="retest")
    sub = parser.add_subparsers(dest="command", required=True)
    for name, func in (("gold", cmd_gold), ("sample", cmd_sample), ("score", cmd_score)):
        item = sub.add_parser(name)
        item.add_argument("--repo", default="F:/AI_Pro_04")
        item.add_argument("--out", default="reports/retest/AI_Pro_04")
        if name == "sample":
            item.add_argument("--seed", type=int, default=20260607)
        item.set_defaults(func=func)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, OSError):
            pass
    args = build_parser().parse_args(argv)
    return int(args.func(args))


if __name__ == "__main__":
    raise SystemExit(main())
