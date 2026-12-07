"""事实 -> 节点/边。纯函数：无 IO、无时间戳、可重放（契约 §4 约束 1）。"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from kb.model import STRONG_REF_KINDS, WEAK_REF_KINDS, canonical
from kb.registry import Registry

CONFIDENCE_RANK = {"high": 0, "medium": 1, "low": 2}

# 各类型 props 的兜底值：缺了它 schema 必挂，所以合成器必须保证最小可校验形态
PROP_DEFAULTS: dict[str, dict[str, Any]] = {
    "requirement": {"acceptance_criteria": []},
    "resource": {"table_or_store": "unknown"},
    "role": {"authz_model": "rbac"},
    "state": {"machine": "unknown"},
    "case": {"priority": "P2"},
    "script": {"path": "unknown", "framework": "unknown"},
    "dataset": {"schema_ref": "unknown"},
    "oracle": {"kind": "assert"},
    "run": {"result": "unknown", "started_at": "1970-01-01T00:00:00Z"},
    "defect": {"severity": "P2"},
    "glossary": {"term": "unknown"},
    "env": {"tier": "unknown"},
    "system": {"repo": "unknown"},
    "domain": {"domain_code": "unknown"},
}

_SEED_SEP = re.compile(r"[^A-Za-z0-9]+")
_REF_KIND_TO_SOURCE = {
    "code": "code",
    "openapi": "openapi",
    "traffic": "traffic",
    "db": "db",
    "ticket": "ticket",
    "doc": "doc",
    "manual": "manual",
}


def sanitize_seed(value: str) -> str:
    text = _SEED_SEP.sub("-", value or "").strip("-").upper()
    return text or "UNNAMED"


# PF-016：api path 值域校验。脏值（中文注释、空格）不得进入节点 ID。
# 不合法直接拒收并记 skipped，不生成节点。
_PATH_VALID = re.compile(r"^/[A-Za-z0-9_{}\/.\-]*$")


def _is_valid_api_path(path: str | None) -> bool:
    """api path 必须 `/` 开头、不含空格与非 ASCII。"""
    if not path or not isinstance(path, str):
        return False
    return bool(_PATH_VALID.match(path))


def _source_of(fact: dict) -> dict:
    refs = fact.get("evidence") or []
    kinds = [r.get("ref_kind") for r in refs if r.get("ref_kind")]
    strong = [k for k in kinds if k in STRONG_REF_KINDS]
    kind = (strong or kinds or ["manual"])[0]
    return {"kind": _REF_KIND_TO_SOURCE.get(kind, "manual"), "refs": refs}


def _merge_refs(a: list[dict], b: list[dict]) -> list[dict]:
    seen = {canonical(r) for r in a}
    out = list(a)
    for ref in b:
        key = canonical(ref)
        if key not in seen:
            seen.add(key)
            out.append(ref)
    return out


@dataclass
class SynthResult:
    nodes: list[dict] = field(default_factory=list)
    edges: list[dict] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


class _Builder:
    def __init__(self, registry: Registry, domain: str, owner: str, today: str):
        self.registry = registry
        self.domain = domain
        self.owner = owner
        self.today = today
        self.nodes: dict[str, dict] = {}
        self.edges: dict[tuple[str, str, str], dict] = {}
        self.notes: list[str] = []
        self.skipped: list[str] = []

    # -- 节点 -------------------------------------------------------------
    def node_id(self, node_type: str, seed: str) -> str:
        prefix = self.registry.prefix_of(node_type)
        if prefix == "?":
            raise KeyError(node_type)
        return f"{prefix}-{self.domain.upper()}-{sanitize_seed(seed)}"

    def upsert_node(
        self,
        node_type: str,
        seed: str,
        *,
        title: str,
        props: dict,
        fact: dict,
        confidence: str | None = None,
    ) -> str:
        node_id = self.node_id(node_type, seed)
        merged = dict(PROP_DEFAULTS.get(node_type, {}))
        merged.update({k: v for k, v in props.items() if v is not None})
        confidence = confidence or fact.get("confidence", "medium")
        existing = self.nodes.get(node_id)
        if existing is None:
            self.nodes[node_id] = {
                "id": node_id,
                "type": node_type,
                "title": title,
                "domain": self.domain,
                "source": _source_of(fact),
                "confidence": confidence,
                "valid_from": self.today,
                "valid_to": None,
                "owner": self.owner,
                "status": "active",
                "tags": [],
                "external_ids": [],
                "props": merged,
            }
        else:
            existing["source"]["refs"] = _merge_refs(existing["source"]["refs"], fact.get("evidence") or [])
            if CONFIDENCE_RANK.get(confidence, 9) < CONFIDENCE_RANK.get(existing["confidence"], 9):
                existing["confidence"] = confidence
            for key, value in merged.items():
                existing["props"].setdefault(key, value)
        return node_id

    def connect(self, src: str, predicate: str, dst: str, fact: dict) -> None:
        rule = self.registry.predicates.get(predicate)
        if rule is None:
            self.notes.append(f"skip edge {predicate}: 谓词未注册")
            return
        key = (src, predicate, dst)
        if key in self.edges:
            self.edges[key]["source"]["refs"] = _merge_refs(
                self.edges[key]["source"]["refs"], fact.get("evidence") or []
            )
            return
        self.edges[key] = {
            "from": src,
            "to": dst,
            "predicate": predicate,
            "source": _source_of(fact),
            "confidence": fact.get("confidence", "medium"),
            "valid_from": self.today,
            "valid_to": None,
            "status": "active",
        }


def _props_for(kind: str, fact: dict) -> tuple[str, dict]:
    """把 fact.attrs 翻译成该节点类型的 props。"""
    attrs = fact.get("attrs") or {}
    hint = fact.get("subject_hint") or {}
    seed = hint.get("id_seed") or attrs.get("name") or "UNNAMED"
    title = attrs.get("title") or attrs.get("name") or seed.replace("-", " ").title()
    if kind == "http_route":
        props = {
            "method": attrs.get("method"),
            "path": attrs.get("path"),
            "auth": attrs.get("auth"),
            "handler_ref": attrs.get("handler_ref"),
            "owner_service": attrs.get("owner_service"),
            "request_schema": attrs.get("request_schema_ref"),
            "response_schema": attrs.get("response_schema_ref"),
        }
        return seed, props
    if kind == "ui_route":
        return seed, {"route": attrs.get("path"), "layout": attrs.get("layout")}
    if kind == "ui_locator":
        return (
            attrs.get("semantic_name") or seed,
            {
                "semantic_name": attrs.get("semantic_name") or seed,
                "selector": attrs.get("selector"),
                "page_route": attrs.get("page_route"),
            },
        )
    if kind == "state_enum":
        return seed, {"machine": attrs.get("enum"), "terminal": None}
    if kind == "test_case":
        return seed, {
            "priority": attrs.get("priority") or "P2",
            "kind": attrs.get("kind"),
            "level": attrs.get("level"),
            "precondition": attrs.get("precondition"),
            "steps": attrs.get("steps"),
            "expected": attrs.get("expected"),
        }
    if kind == "doc_section":
        return seed, {"acceptance_criteria": attrs.get("acceptance_criteria") or []}
    if kind == "defect_record":
        return seed, {"severity": attrs.get("severity") or "P2"}
    if kind == "async_channel":
        return seed, {"trigger": attrs.get("channel")}
    if kind == "event":
        return seed, {"trigger": attrs.get("trigger") or attrs.get("channel")}
    return seed, dict(attrs)


def synthesize(
    facts_doc: dict,
    registry: Registry,
    *,
    domain: str,
    owner: str = "kb",
    today: str,
) -> SynthResult:
    b = _Builder(registry, domain, owner, today)
    facts: list[dict] = list(facts_doc.get("facts") or [])

    mapping = registry.synthesis_fact_to_node
    by_kind: dict[str, list[dict]] = {}
    for fact in facts:
        by_kind.setdefault(str(fact.get("kind")), []).append(fact)

    # 1) 事实 -> 节点（声明式映射）
    for fact in facts:
        kind = str(fact.get("kind"))
        node_type = mapping.get(kind)
        if not node_type:
            continue
        hint = fact.get("subject_hint") or {}
        if hint.get("type") and hint["type"] != node_type:
            node_type = hint["type"]
        default_seed, props = _props_for(kind, fact)
        seed = hint.get("id_seed") or default_seed
        # PF-016：http_route 的 path 必须通过值域校验，脏值不生成节点
        if kind == "http_route":
            path = (fact.get("attrs") or {}).get("path")
            if not _is_valid_api_path(path):
                b.skipped.append(f"http_route: path 不合法 {path!r}（须 / 开头、不含空格与非 ASCII），拒收")
                continue
        try:
            b.upsert_node(node_type, seed, title=str(hint.get("id_seed") or seed), props=props, fact=fact)
        except KeyError:
            b.skipped.append(f"{kind}: 未知节点类型 {node_type}")
            continue

    # 2) 事件节点（api/ui_route 的 event_seed）
    for fact in facts:
        if fact.get("kind") != "http_route":
            continue
        attrs = fact.get("attrs") or {}
        seed = attrs.get("event_seed")
        if not seed:
            continue
        event_id = b.upsert_node(
            "event",
            seed,
            title=str(attrs.get("event_title") or seed),
            props={"trigger": f"{attrs.get('method')} {attrs.get('path')}", "role": attrs.get("role")},
            fact=fact,
        )
        api_id = b.node_id("api", (fact.get("subject_hint") or {}).get("id_seed") or seed)
        if api_id in b.nodes:
            b.connect(api_id, "IMPLEMENTS", event_id, fact)

    # 3) 状态守卫：guard(state) 命中 state 节点 -> GUARDS(state->event)
    api_by_handler = {
        (n["props"].get("handler_ref") or ""): nid
        for nid, n in b.nodes.items()
        if n["type"] == "api"
    }
    state_ids = [nid for nid, n in b.nodes.items() if n["type"] == "state"]
    for fact in by_kind.get("guard", []):
        attrs = fact.get("attrs") or {}
        if attrs.get("guard_kind") != "state":
            continue
        handler = attrs.get("applies_to") or ""
        api_id = api_by_handler.get(handler)
        if not api_id and handler:
            candidate = b.node_id("api", handler)
            api_id = candidate if candidate in b.nodes else None
        if not api_id:
            b.notes.append(f"guard 未匹配到接口: {handler}")
            continue
        target_state = None
        machine = attrs.get("machine")
        if machine:
            candidate = b.node_id("state", str(machine))
            target_state = candidate if candidate in b.nodes else None
        if target_state is None and len(state_ids) == 1:
            target_state = state_ids[0]
        if target_state is None:
            b.notes.append("guard(state) 无法确定所属状态机")
            continue
        for edge in list(b.edges.values()):
            if edge["from"] == api_id and edge["predicate"] == "IMPLEMENTS":
                b.edges[(target_state, "GUARDS", edge["to"])] = {
                    "from": target_state,
                    "to": edge["to"],
                    "predicate": "GUARDS",
                    "assert": attrs.get("expression"),
                    "source": _source_of(fact),
                    "confidence": fact.get("confidence", "medium"),
                    "valid_from": b.today,
                    "valid_to": None,
                    "status": "active",
                }

    # 4) 鉴权：guard(auth) + role -> AUTHORIZES
    for fact in by_kind.get("guard", []):
        attrs = fact.get("attrs") or {}
        if attrs.get("guard_kind") != "auth":
            continue
        role = attrs.get("role")
        handler = attrs.get("applies_to") or ""
        api_id = api_by_handler.get(handler)
        if not api_id and handler:
            candidate = b.node_id("api", handler)
            api_id = candidate if candidate in b.nodes else None
        if not role or not api_id:
            continue
        role_id = b.upsert_node(
            "role", role, title=str(role), props={"authz_model": "rbac"}, fact=fact
        )
        for edge in list(b.edges.values()):
            if edge["from"] == api_id and edge["predicate"] == "IMPLEMENTS":
                b.connect(role_id, "AUTHORIZES", edge["to"], fact)

    # 5) 用例覆盖：test_case.attrs.covers（seed 或完整 id）
    for fact in by_kind.get("test_case", []):
        attrs = fact.get("attrs") or {}
        case_id = b.node_id(
            "case", (fact.get("subject_hint") or {}).get("id_seed") or attrs.get("name") or "CASE"
        )
        for target in attrs.get("covers") or []:
            target_id = target if target in b.nodes else None
            if target_id is None:
                for nid, node in b.nodes.items():
                    if nid.endswith("-" + sanitize_seed(str(target))):
                        target_id = nid
                        break
            if target_id:
                b.connect(case_id, "COVERS", target_id, fact)
            else:
                b.notes.append(f"covers 未匹配到资产: {target}")
        requirement = attrs.get("requirement")
        if requirement:
            req_id = requirement if requirement in b.nodes else None
            if req_id is None:
                req_id = b.node_id("requirement", str(requirement))
            if req_id in b.nodes:
                b.connect(case_id, "DERIVED_FROM", req_id, fact)

    # 6) 声明式 join 规则（LOCATES / CALLS / REGRESSES）
    for rule in registry.synthesis_edge_rules:
        from_fact, to_fact = rule.get("from_fact"), rule.get("to_fact")
        from_key, to_key = rule.get("from_key"), rule.get("to_key")
        predicate = rule.get("predicate")
        if not all([from_fact, to_fact, from_key, to_key, predicate]):
            continue
        to_lookup: dict[tuple, str] = {}
        for fact in by_kind.get(to_fact, []):
            attrs = fact.get("attrs") or {}
            key_vals = [attrs.get(to_key)]
            for extra_from, extra_to in rule.get("also") or []:
                key_vals.append(attrs.get(extra_to))
            node_id = _fact_node_id(b, to_fact, fact)
            if node_id:
                to_lookup[tuple(key_vals)] = node_id
        for fact in by_kind.get(from_fact, []):
            attrs = fact.get("attrs") or {}
            key_vals = [attrs.get(from_key)]
            for extra_from, extra_to in rule.get("also") or []:
                key_vals.append(attrs.get(extra_from))
            dst = to_lookup.get(tuple(key_vals))
            src = _fact_node_id(b, from_fact, fact) or _find_page(b, attrs)
            if dst and src:
                b.connect(src, predicate, dst, fact)

    nodes = [b.nodes[k] for k in sorted(b.nodes)]
    edges = [b.edges[k] for k in sorted(b.edges)]
    return SynthResult(nodes=nodes, edges=edges, notes=b.notes, skipped=b.skipped)


def _fact_node_id(b: _Builder, kind: str, fact: dict) -> str | None:
    node_type = b.registry.synthesis_fact_to_node.get(kind)
    if not node_type:
        return None
    hint = fact.get("subject_hint") or {}
    seed = hint.get("id_seed") or _props_for(kind, fact)[0]
    try:
        return b.node_id(node_type, seed)
    except KeyError:
        return None


def _seed_from_expression(expression: str) -> str:
    match = re.search(r"[A-Z][A-Z0-9_]{2,}", expression or "")
    return match.group(0) if match else "STATE"


def _find_page(b: _Builder, attrs: dict) -> str | None:
    """ui_call 这类事实不产生节点，需回到所属页面（page_route / from_route）。"""
    route = attrs.get("page_route") or attrs.get("from_route")
    if not route:
        return None
    for nid, node in b.nodes.items():
        if node["type"] == "page" and node["props"].get("route") == route:
            return nid
    return None
