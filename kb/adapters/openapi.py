"""OpenAPI 3.x 适配器：一份契约文件换一整域接口资产。

支持：OpenAPI 3.0/3.1、本地 $ref、requestBody/responses/security。
不支持：Swagger 2.0（记 degraded，不猜）。
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import yaml

from kb.adapters.base import AdapterMeta, facts_document, make_fact

METHODS = ("get", "post", "put", "patch", "delete", "head", "options")
_WRITE_METHODS = {"post", "put", "patch", "delete"}


def _pointer(path: str, method: str) -> str:
    return "/paths/" + path.replace("~", "~0").replace("/", "~1") + "/" + method


def _resolve(doc: dict, node: Any, depth: int = 0) -> Any:
    """解析本地 $ref（#/...），带深度上限防循环。"""
    if depth > 12 or not isinstance(node, dict):
        return node
    ref = node.get("$ref")
    if not isinstance(ref, str) or not ref.startswith("#/"):
        return node
    target: Any = doc
    for part in ref[2:].split("/"):
        part = part.replace("~1", "/").replace("~0", "~")
        if not isinstance(target, dict) or part not in target:
            return node
        target = target[part]
    return _resolve(doc, target, depth + 1)


def _ref_name(schema: Any) -> str | None:
    if isinstance(schema, dict):
        ref = schema.get("$ref")
        if isinstance(ref, str):
            return ref.rsplit("/", 1)[-1]
    return None


def _sanitize(value: str) -> str:
    out = []
    for ch in value:
        out.append(ch.upper() if ch.isalnum() else "-")
    text = "".join(out)
    while "--" in text:
        text = text.replace("--", "-")
    return text.strip("-") or "UNNAMED"


def _fields(schema: dict) -> list[dict]:
    fields: list[dict] = []
    required = set(schema.get("required") or [])
    props = schema.get("properties") or {}
    if not isinstance(props, dict):
        return fields
    for name, spec in props.items():
        spec = spec if isinstance(spec, dict) else {}
        constraints = []
        for key in ("maxLength", "minLength", "minimum", "maximum", "pattern", "enum", "format"):
            if key in spec:
                constraints.append(f"{key}={spec[key]}")
        field: dict[str, Any] = {
            "name": name,
            "type": str(spec.get("type") or ("ref:" + _ref_name(spec) if _ref_name(spec) else "unknown")),
        }
        if name in required:
            field["required"] = True
        if constraints:
            field["constraints"] = [c[:120] for c in constraints]
        fields.append(field)
    return fields


def _security_names(security: Any) -> str | None:
    if not isinstance(security, list) or not security:
        return None
    names: list[str] = []
    for entry in security:
        if isinstance(entry, dict):
            names.extend(str(k) for k in entry)
    return ",".join(sorted(set(names))) or None


class OpenAPIAdapter:
    meta = AdapterMeta(
        name="openapi",
        version="0.1.0",
        language="other",
        frameworks=["openapi"],
        capabilities=["http_route", "schema_def", "guard", "build_meta"],
        coverage={"http_route": 1.0, "schema_def": 0.95, "guard": 0.9},
    )

    def extract(self, options: dict[str, Any]) -> dict[str, Any]:
        commit = str(options.get("commit") or "")
        rel_root = str(options.get("repo_root") or "")
        files = [Path(p) for p in options.get("files") or []]
        facts: list[dict] = []
        degraded: dict[str, Any] = {"missing_capabilities": [], "notes": []}

        for path in files:
            try:
                text = path.read_text(encoding="utf-8")
                doc = json.loads(text) if path.suffix.lower() == ".json" else yaml.safe_load(text)
            except (OSError, UnicodeDecodeError, yaml.YAMLError, json.JSONDecodeError) as exc:
                degraded["notes"].append(f"{path.name}: 无法解析 ({exc})")
                continue
            if not isinstance(doc, dict):
                degraded["notes"].append(f"{path.name}: 不是对象")
                continue
            version = str(doc.get("openapi") or "")
            if not version.startswith("3."):
                degraded["notes"].append(
                    f"{path.name}: 仅支持 OpenAPI 3.x，实际 openapi={version or 'empty'}"
                )
                continue
            rel = self._rel(path, rel_root)
            facts.extend(self._extract_doc(doc, rel, commit, degraded))
            facts.append(
                make_fact(
                    kind="build_meta",
                    evidence=[{"ref_kind": "openapi", "file": rel, "pointer": "/"}],
                    attrs={"file": rel, "openapi": version, "paths": len(doc.get("paths") or {})},
                    confidence="high",
                )
            )
        if not any(f["kind"] == "http_route" for f in facts):
            degraded["missing_capabilities"].append("http_route")
        return facts_document(
            self.meta,
            root=rel_root or ".",
            commit=commit,
            facts=facts,
            degraded=degraded if (degraded["notes"] or degraded["missing_capabilities"]) else None,
        )

    # -- 内部 -------------------------------------------------------------
    @staticmethod
    def _rel(path: Path, root: str) -> str:
        if not root:
            return str(path).replace("\\", "/")
        try:
            return path.resolve().relative_to(Path(root).resolve()).as_posix()
        except (ValueError, OSError):
            return path.as_posix()

    def _extract_doc(
        self, doc: dict, rel: str, commit: str, degraded: dict[str, Any]
    ) -> list[dict]:
        facts: list[dict] = []
        global_security = doc.get("security")
        schemas = ((doc.get("components") or {}).get("schemas")) or {}

        for name, schema in schemas.items():
            schema = _resolve(doc, schema) if isinstance(schema, dict) else {}
            if str(schema.get("type")) != "object":
                continue
            attrs = {
                "name": str(name),
                "origin": "openapi",
                "fields": _fields(schema),
            }
            facts.append(
                make_fact(
                    kind="schema_def",
                    evidence=[
                        {
                            "ref_kind": "openapi",
                            "file": rel,
                            "pointer": "/components/schemas/" + str(name).replace("~", "~0").replace("/", "~1"),
                        }
                    ],
                    attrs=attrs,
                    id_seed=_sanitize(str(name)),
                    node_type="api",
                    confidence="high",
                    source_symbol=f"#/components/schemas/{name}",
                )
            )

        for raw_path, item in (doc.get("paths") or {}).items():
            if not isinstance(item, dict):
                continue
            for method in METHODS:
                op = item.get(method)
                if not isinstance(op, dict):
                    continue
                path = str(raw_path)
                operation_id = str(op.get("operationId") or "")
                seed = _sanitize(operation_id or f"{method}-{path}")
                body = _resolve(doc, ((op.get("requestBody") or {}).get("content") or {}).get("application/json", {}))
                request_ref = _ref_name((body or {}).get("schema")) if isinstance(body, dict) else None
                responses = op.get("responses") or {}
                success = responses.get("200") or responses.get("201") or {}
                success = _resolve(doc, success)
                resp_schema = (((success.get("content") or {}).get("application/json") or {}).get("schema"))
                response_ref = _ref_name(resp_schema)

                attrs = {
                    "method": method.upper(),
                    "path": path,
                    "framework": "openapi",
                    "auth": _security_names(op.get("security") or global_security),
                    "request_schema_ref": request_ref,
                    "response_schema_ref": response_ref,
                    "handler_ref": operation_id or None,
                }
                if method in _WRITE_METHODS:
                    attrs["event_seed"] = seed
                    attrs["event_title"] = str(op.get("summary") or operation_id or seed)
                role = op.get("x-kb-role")
                if role:
                    attrs["role"] = str(role)

                evidence = [{"ref_kind": "openapi", "file": rel, "pointer": _pointer(path, method)}]
                facts.append(
                    make_fact(
                        kind="http_route",
                        evidence=evidence,
                        attrs=attrs,
                        id_seed=seed,
                        node_type="api",
                        confidence="high",
                        source_symbol=f"{method.upper()} {path}",
                    )
                )
                if attrs["auth"]:
                    facts.append(
                        make_fact(
                            kind="guard",
                            evidence=evidence,
                            attrs={
                                "guard_kind": "auth",
                                "expression": attrs["auth"],
                                "applies_to": operation_id or seed,
                                "role": role,
                            },
                            id_seed=seed,
                            node_type="event",
                            confidence="medium",
                        )
                    )
        return facts
