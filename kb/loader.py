"""spec 加载：YAML 必须落在 JSON 兼容子集内（契约 P7）。

为什么：`valid_from: 2026-03-01` 不加引号会被 PyYAML 解析成 date 对象，
JSON Schema 判 `type: string` 失败 —— 这是假失败，必须在加载期就以 E001 拦下并给行号。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import yaml

from kb.model import Violation

_JSON_TAGS = {
    "tag:yaml.org,2002:timestamp",
}


class _UniqueKeyLoader(yaml.SafeLoader):
    """重复键静默覆盖是知识库里最隐蔽的数据损坏，直接报错。"""


def _construct_mapping(loader: _UniqueKeyLoader, node: yaml.MappingNode, deep: bool = False):
    mapping: dict[Any, Any] = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        if key in mapping:
            raise yaml.constructor.ConstructorError(
                "while constructing a mapping",
                node.start_mark,
                f"duplicate key {key!r}",
                key_node.start_mark,
            )
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeyLoader.add_constructor(
    yaml.resolver.BaseResolver.DEFAULT_MAPPING_TAG, _construct_mapping
)


@dataclass
class Item:
    data: dict[str, Any]
    path: str

    @property
    def id(self) -> str:
        return str(self.data.get("id") or self.data.get("from", "?"))


@dataclass
class SpecData:
    nodes: list[Item] = field(default_factory=list)
    edges: list[Item] = field(default_factory=list)
    violations: list[Violation] = field(default_factory=list)
    degraded: list[dict[str, str]] = field(default_factory=list)
    files: list[str] = field(default_factory=list)

    def node_by_id(self) -> dict[str, Item]:
        return {item.id: item for item in self.nodes}


def _rel(path: Path, root: Path) -> str:
    try:
        return path.relative_to(root).as_posix()
    except ValueError:
        return path.as_posix()


def scan_yaml(path: Path) -> list[Violation]:
    """静态检查：多文档 / 时间戳隐式类型 / 锚点别名。"""
    problems: list[Violation] = []
    text = path.read_text(encoding="utf-8")
    try:
        docs = list(yaml.compose_all(text, Loader=yaml.SafeLoader))
    except yaml.YAMLError as exc:
        mark = getattr(exc, "problem_mark", None)
        line = mark.line + 1 if mark else None
        problems.append(
            Violation(
                code="E001",
                message=f"YAML 解析失败: {getattr(exc, 'problem', exc)}",
                subject_type="file",
                subject_id=path.name,
                pointer=f"/line/{line}" if line else None,
                hint="P7：spec 必须是 JSON 兼容子集",
            )
        )
        return problems

    real_docs = [d for d in docs if d is not None]
    if len(real_docs) > 1:
        problems.append(
            Violation(
                code="E001",
                message=f"发现 {len(real_docs)} 个 YAML 文档，spec 只允许单文档",
                subject_type="file",
                subject_id=path.name,
            )
        )

    def walk(node: yaml.Node) -> None:
        tag = getattr(node, "tag", "")
        if tag in _JSON_TAGS:
            problems.append(
                Violation(
                    code="E001",
                    message=f"隐式时间戳（{tag.split(':')[-1]}）会导致 JSON Schema 假失败",
                    subject_type="file",
                    subject_id=path.name,
                    pointer=f"/line/{node.start_mark.line + 1}",
                    hint='日期/时间必须加引号，如 valid_from: "2026-03-01"',
                )
            )
        if getattr(node, "anchor", None):
            problems.append(
                Violation(
                    code="E001",
                    message=f"使用了 YAML 锚点 &{node.anchor}，禁止（P7）",
                    subject_type="file",
                    subject_id=path.name,
                    pointer=f"/line/{node.start_mark.line + 1}",
                )
            )
        for child in getattr(node, "value", []) or []:
            if isinstance(child, yaml.Node):
                walk(child)
            elif isinstance(child, tuple):
                for sub in child:
                    if isinstance(sub, yaml.Node):
                        walk(sub)

    for doc in real_docs:
        walk(doc)
    return problems


def load_yaml_file(path: Path) -> Any:
    return yaml.load(path.read_text(encoding="utf-8"), Loader=_UniqueKeyLoader)


def load_spec(root: Path) -> SpecData:
    root = Path(root)
    spec = SpecData()
    for kind, sub, bucket in (("node", "nodes", spec.nodes), ("edge", "edges", spec.edges)):
        directory = root / "spec" / sub
        if not directory.is_dir():
            spec.degraded.append({"source": f"spec/{sub}", "reason": "directory missing"})
            continue
        for path in sorted(directory.glob("*.yaml")) + sorted(directory.glob("*.yml")):
            rel = _rel(path, root)
            spec.files.append(rel)
            try:
                problems = scan_yaml(path)
                if problems:
                    for p in problems:
                        p.path = rel
                    spec.violations.extend(problems)
                    continue
                data = load_yaml_file(path)
            except (OSError, UnicodeDecodeError) as exc:
                spec.degraded.append({"source": rel, "reason": f"unreadable: {exc}"})
                continue
            except yaml.YAMLError as exc:
                spec.violations.append(
                    Violation(
                        code="E001",
                        message=f"YAML 解析失败: {getattr(exc, 'problem', exc)}",
                        subject_type=kind,
                        subject_id=path.name,
                        path=rel,
                    )
                )
                continue
            key = "nodes" if kind == "node" else "edges"
            entries = (data or {}).get(key) or []
            if not isinstance(entries, list):
                spec.violations.append(
                    Violation(
                        code="E001",
                        message=f"{rel} 的 {key} 必须是数组",
                        subject_type=kind,
                        subject_id=path.name,
                        path=rel,
                    )
                )
                continue
            for entry in entries:
                if isinstance(entry, dict):
                    bucket.append(Item(entry, rel))
                else:
                    spec.violations.append(
                        Violation(
                            code="E001",
                            message=f"{rel} 的 {key} 元素必须是对象",
                            subject_type=kind,
                            subject_id=path.name,
                            path=rel,
                        )
                    )
    _apply_overrides(root, spec)
    return spec


def _apply_overrides(root: Path, spec: SpecData) -> None:
    """人工校准：先抽取再叠加，永不覆盖原始抽取产物。"""
    directory = Path(root) / "overrides"
    if not directory.is_dir():
        return
    for path in sorted(directory.glob("*.yaml")) + sorted(directory.glob("*.yml")):
        rel = _rel(path, root)
        try:
            data = load_yaml_file(path) or {}
        except yaml.YAMLError as exc:
            spec.violations.append(
                Violation(
                    code="E001",
                    message=f"overrides 解析失败: {getattr(exc, 'problem', exc)}",
                    subject_type="file",
                    subject_id=path.name,
                    path=rel,
                )
            )
            continue
        for entry in data.get("nodes") or []:
            target = next((i for i in spec.nodes if i.id == entry.get("id")), None)
            if target is None:
                spec.violations.append(
                    Violation(
                        code="E004",
                        message=f"override 指向不存在的节点 {entry.get('id')}",
                        subject_type="node",
                        subject_id=str(entry.get("id")),
                        path=rel,
                    )
                )
                continue
            _deep_merge(target.data, entry.get("patch") or {})
            target.data.setdefault("_overridden", True)
        for entry in data.get("edges") or []:
            key = (entry.get("from"), entry.get("predicate"), entry.get("to"))
            for item in spec.edges:
                d = item.data
                if (d.get("from"), d.get("predicate"), d.get("to")) == key:
                    _deep_merge(d, entry.get("patch") or {})
                    break


def _deep_merge(dst: dict, patch: dict) -> None:
    for key, value in patch.items():
        if isinstance(value, dict) and isinstance(dst.get(key), dict):
            _deep_merge(dst[key], value)
        else:
            dst[key] = value
