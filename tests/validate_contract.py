#!/usr/bin/env python3
"""契约自检：校验 spec/ 下的示例是否符合 schema + registry 语义。

只实现 E001 / E003 / E004 / E005 / E011 五类，用于示例与文档的自洽性验证；
完整的 kb check（含 E006 漂移、E007 生命周期、E008 争议、E010 域归属、W 码与 policy）
由真正的 CLI 实现承担，见 docs/kb-cli-contract.md §4。

用法:
    py -3 tests/validate_contract.py
退出码:
    0 通过 / 1 存在问题 / 2 依赖或输入缺失
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

try:
    import yaml
    import jsonschema
except ImportError:  # pragma: no cover
    print("need: pip install pyyaml jsonschema", file=sys.stderr)
    raise SystemExit(2)

ROOT = Path(__file__).resolve().parent.parent
SCHEMA = ROOT / "schema"

for _stream in (sys.stdout, sys.stderr):  # Windows 控制台默认 GBK，统一转 UTF-8
    try:
        _stream.reconfigure(encoding="utf-8")
    except (AttributeError, OSError):
        pass


def load_json(name: str) -> dict:
    return json.loads((SCHEMA / name).read_text(encoding="utf-8"))


def main() -> int:
    node_schema = load_json("node.schema.json")
    edge_schema = load_json("edge.schema.json")
    report_schema = load_json("report.schema.json")
    registry = yaml.safe_load((SCHEMA / "registry.yaml").read_text(encoding="utf-8"))

    node_validator = jsonschema.Draft202012Validator(node_schema)
    edge_validator = jsonschema.Draft202012Validator(edge_schema)
    jsonschema.Draft202012Validator.check_schema(report_schema)

    nodes: list[dict] = []
    edges: list[dict] = []
    for path in sorted((ROOT / "spec" / "nodes").glob("*.yaml")):
        nodes += yaml.safe_load(path.read_text(encoding="utf-8"))["nodes"]
    for path in sorted((ROOT / "spec" / "edges").glob("*.yaml")):
        edges += yaml.safe_load(path.read_text(encoding="utf-8"))["edges"]

    problems: list[str] = []

    def report(code: str, msg: str) -> None:
        problems.append(f"[{code}] {msg}")

    # --- 节点 ---
    for node in nodes:
        for err in node_validator.iter_errors(node):
            where = "/".join(str(p) for p in err.path)
            report("E001", f"{node.get('id')} :: {where} :: {err.message[:200]}")

        spec = registry["node_types"].get(node.get("type", ""), {})
        prefix = spec.get("prefix")
        if prefix and not node["id"].startswith(prefix + "-"):
            report("E003", f"{node['id']} 前缀应为 {prefix}-")

        domain_seg = node["id"].split("-")[1] if node["id"].count("-") >= 2 else ""
        if domain_seg != node.get("domain", "").upper():
            report("E003", f"{node['id']} 的 DOMAIN 段应为 {node.get('domain', '').upper()}")

        props = node.get("props") or {}
        missing = [p for p in spec.get("props_required", []) if p not in props]
        if missing:
            report("E001", f"{node['id']} 缺少 registry 要求的 props: {missing}")

    ids = [n["id"] for n in nodes]
    for dup in sorted({i for i in ids if ids.count(i) > 1}):
        report("E003", f"重复 ID: {dup}")

    # --- 边 ---
    node_type = {n["id"]: n["type"] for n in nodes}
    for edge in edges:
        for err in edge_validator.iter_errors(edge):
            where = "/".join(str(p) for p in err.path)
            report("E001", f"{edge.get('from')}->{edge.get('to')} :: {where} :: {err.message[:200]}")

        for side in ("from", "to"):
            if edge[side] not in node_type:
                report("E004", f"悬空引用 {side}={edge[side]} ({edge['predicate']})")

        rule = registry["predicates"].get(edge["predicate"], {})
        for side in ("from", "to"):
            actual = node_type.get(edge[side])
            allowed = rule.get(side, [])
            if actual and "any" not in allowed and actual not in allowed:
                report("E005", f"{edge['predicate']} 的 {side} 不允许 {actual}，允许 {allowed}")

    # --- 外部 ID 冲突 ---
    seen: dict[tuple[str, str], str] = {}
    for node in nodes:
        for ext in node.get("external_ids") or []:
            key = (ext["system"], ext["key"])
            if key in seen and seen[key] != node["id"]:
                report("E011", f"{key} 同时映射到 {seen[key]} 与 {node['id']}")
            seen[key] = node["id"]

    # --- 输出 ---
    for line in sorted(problems):
        print(line)
    print(f"\nnodes={len(nodes)} edges={len(edges)} problems={len(problems)}")
    return 1 if problems else 0


if __name__ == "__main__":
    raise SystemExit(main())
