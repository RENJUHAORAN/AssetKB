"""O2 contract 判定：响应是否符合同一份 OpenAPI schema。

设计要点（与 O1 assert 的分工）：
  - O1 判"某个字段应该是多少值"——业务语义，需人写；
  - O2 判"结构对不对"——类型/必填/枚举/数组元素，**不需要人写**，直接从契约生成。
  - 两者共用四态与三段式失败信息，runner 侧无差别调用。

oracle 节点用法：
    props:
      kind: contract
      schema_ref: Order             # components/schemas 里的名字
      fields: ["$.data"]            # 可选：只校验响应里的某个子结构（默认整份）
      severity: block

为什么不用 jsonschema 直接校验整份响应：
  接口响应常包一层 {code,message,data}，契约描述的是 data。
  所以需要 fields 指定校验入口点，否则会把信封字段全判成"多余字段"。
"""
from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import jsonschema
import yaml

from kb.oracle import ERROR, FAIL, PASS, OracleResult, resolve_path, _parse_jsonpath


class ContractError(ValueError):
    """契约本身不可用（找不到 schema / 非法定义）。"""


# ---------------------------------------------------------------------------
# 契约加载与编译
# ---------------------------------------------------------------------------
@dataclass
class ContractSet:
    """从 OpenAPI 文档里抽出的可校验 schema 集合。"""

    source: str
    schemas: dict[str, dict] = field(default_factory=dict)
    validators: dict[str, jsonschema.Draft202012Validator] = field(default_factory=dict)

    def has(self, name: str) -> bool:
        return name in self.schemas

    def validate(self, name: str, payload: Any) -> list[str]:
        """返回错误消息列表（空 = 通过）。"""
        validator = self.validators.get(name)
        if validator is None:
            raise ContractError(f"未编译的 schema: {name}")
        errors: list[str] = []
        for err in sorted(validator.iter_errors(payload), key=lambda e: list(e.path)):
            location = "/".join(str(p) for p in err.path) or "<root>"
            errors.append(f"{location}: {err.message}")
        return errors


def _resolve_refs(doc: dict, node: Any, depth: int = 0) -> Any:
    """把 $ref 内联展开（仅本地 #/ 引用），供 jsonschema 使用。"""
    if depth > 20 or not isinstance(node, dict):
        return node
    ref = node.get("$ref")
    if isinstance(ref, str) and ref.startswith("#/"):
        target: Any = doc
        for part in ref[2:].split("/"):
            part = part.replace("~1", "/").replace("~0", "~")
            if not isinstance(target, dict) or part not in target:
                return node
            target = target[part]
        return _resolve_refs(doc, target, depth + 1)
    out: dict[str, Any] = {}
    for key, value in node.items():
        if isinstance(value, dict):
            out[key] = _resolve_refs(doc, value, depth + 1)
        elif isinstance(value, list):
            out[key] = [
                _resolve_refs(doc, item, depth + 1) if isinstance(item, dict) else item
                for item in value
            ]
        else:
            out[key] = value
    return out


def load_contract(path: Path) -> ContractSet:
    """从 OpenAPI 3.x 文件加载可校验的 schema。"""
    path = Path(path)
    if not path.is_file():
        raise ContractError(f"契约文件不存在: {path}")
    try:
        text = path.read_text(encoding="utf-8")
        doc = yaml.safe_load(text)
    except (OSError, UnicodeDecodeError, yaml.YAMLError) as exc:
        raise ContractError(f"契约解析失败: {exc}") from exc
    if not isinstance(doc, dict) or not str(doc.get("openapi") or "").startswith("3."):
        raise ContractError(f"仅支持 OpenAPI 3.x: {path}")

    raw_schemas = ((doc.get("components") or {}).get("schemas")) or {}
    compiled: dict[str, dict] = {}
    for name, schema in raw_schemas.items():
        if not isinstance(schema, dict):
            continue
        compiled[str(name)] = _resolve_refs(doc, schema)

    contract = ContractSet(source=path.as_posix(), schemas=compiled)
    for name, schema in compiled.items():
        try:
            jsonschema.Draft202012Validator.check_schema(schema)
        except jsonschema.SchemaError:
            # 契约本身违规不影响其它 schema 的校验，跳过并在 has() 里体现为不可用
            continue
        contract.validators[name] = jsonschema.Draft202012Validator(schema)
    return contract


# ---------------------------------------------------------------------------
# 判定
# ---------------------------------------------------------------------------
def evaluate_contract(
    oracle_id: str,
    *,
    contract: ContractSet,
    schema_ref: str,
    payload: Any,
    fields: list[str] | None = None,
    message: str = "",
    evidence: dict | None = None,
    trace: list[str] | None = None,
) -> OracleResult:
    """校验 payload（或 payload 的某个子路径）是否符合 schema_ref。

    四态：
      - 契约不可用（schema 不存在/未编译）-> error（不是 fail，避免误判为产品缺陷）
      - 取不到 fields 指定的路径 -> error（契约要求校验的位置没有数据）
      - 校验有错 -> fail
      - 通过 -> pass
    """
    base = {
        "oracle_id": oracle_id,
        "expected": f"符合契约 {schema_ref}",
        "evidence": evidence or {},
        "trace": trace or [],
    }

    if not contract.has(schema_ref):
        return OracleResult(
            result=ERROR,
            message=f"契约中找不到 schema: {schema_ref}（{contract.source}）",
            actual="",
            **base,
        )
    if schema_ref not in contract.validators:
        return OracleResult(
            result=ERROR,
            message=f"schema 定义非法，无法编译: {schema_ref}",
            actual="",
            **base,
        )

    target = payload
    checked_paths: list[str] = []
    for path in fields or []:
        tokens = _parse_jsonpath(path)
        if not tokens and path != "$":
            return OracleResult(
                result=ERROR,
                message=f"fields 里的路径不是合法 JSONPath: {path}",
                actual="",
                **base,
            )
        try:
            target = resolve_path(payload, tokens) if tokens else payload
        except Exception as exc:  # noqa: BLE001 - 统一转 error
            return OracleResult(
                result=ERROR,
                message=f"取不到校验入口 {path}: {exc}",
                actual="",
                **base,
            )
        checked_paths.append(path)

    errors = contract.validate(schema_ref, target)
    entry = ", ".join(checked_paths) if checked_paths else "整份 payload"
    if errors:
        return OracleResult(
            result=FAIL,
            message=message or f"响应不符合契约 {schema_ref}",
            actual=f"{entry} 校验失败（{len(errors)} 处）: " + "; ".join(errors[:5]),
            **base,
        )
    return OracleResult(
        result=PASS,
        message=message,
        actual=f"{entry} 通过 {schema_ref} 校验",
        **base,
    )


def build_contract_from_spec_node(node: dict) -> tuple[str, list[str]] | None:
    """从 `schema_def` 类型的 fact/节点反推 (schema_ref, fields)，用于自动生成 oracle。"""
    props = node.get("props") or node.get("attrs") or {}
    name = props.get("name")
    if not name:
        return None
    origin = props.get("origin")
    if origin != "openapi":
        return None
    return str(name), []
