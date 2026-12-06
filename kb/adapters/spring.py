"""Spring MVC / Spring Security 适配器（正则 + 符号表，无第三方 AST 依赖）。

只做静态可判定的事；反射/注解处理器/字符串拼接一律不给结论，记 degraded。

状态迁移回连事件的路径：
  1. 在 Service 里发现 `if (getStatus() == PENDING) { setStatus(APPROVED); }`
  2. 记录宿主方法 `OrderService#approve`
  3. 用「字段类型 -> 调用点」的迷你符号表，找到调用它的 Controller 方法
  4. 产出 guard(state) fact，applies_to = `OrderController#approve`（= api 的 handler_ref）
  5. 合成器据此建 GUARDS(state -> event)
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from kb.adapters.base import AdapterMeta, code_evidence, facts_document, make_fact

_ROUTE = re.compile(r"@(Get|Post|Put|Patch|Delete|Request)Mapping")
_CLASS = re.compile(r"\bclass\s+(\w+)")
_METHOD = re.compile(r"(?:public|private|protected)\s+[^;{()]*?\b(\w+)\s*\(")
_AUTH = re.compile(r"@PreAuthorize\s*\(\s*(?:value\s*=\s*)?\"([^\"]*)\"")
_ROLE = re.compile(r"has(?:Any)?Role\s*\(\s*'([^']+)'")
_ENUM = re.compile(r"\benum\s+(\w+)\s*\{", re.S)
_DTO = re.compile(r"\bclass\s+(\w+(?:Request|Response|Dto|DTO))\b")
_FIELD = re.compile(
    r"(?P<annos>(?:^\s*@[\w.]+(?:\([^)]*\))?\s*$\n)*)"
    r"^\s*private\s+(?P<type>[\w<>\[\],.\s]+?)\s+(?P<name>\w+)\s*;",
    re.M,
)
_FIELD_DECL = re.compile(
    r"^\s*(?:private|protected|public)\s+(?:static\s+)?(?:final\s+)?([\w.<>\[\]]+)\s+(\w+)\s*[;=]",
    re.M,
)
_INVOCATION = re.compile(r"(\w+)\s*\.\s*(\w+)\s*\(")
_THIS_CALL = re.compile(r"\bthis\s*\.\s*(\w+)\s*\(")
_TRANSITION = re.compile(
    r"if\s*\((?P<cond>.*?getStatus\(\)\s*==\s*[\w.]*?(?P<from>[A-Z][A-Z0-9_]+).*?)\)\s*\{(?P<body>[^}]*)\}",
    re.S,
)
_SET_STATUS = re.compile(r"setStatus\s*\(\s*[\w.]*?(?P<to>[A-Z][A-Z0-9_]+)\s*\)")
_SET_STATUS_BARE = re.compile(
    r"(?P<var>[A-Za-z_$][\w$]*)\s*\.\s*setStatus\s*\(\s*[\w.]*?(?P<to>[A-Z][A-Z0-9_]+)\s*\)"
)
_GET_STATUS_GUARD = re.compile(
    r"(?P<var>[A-Za-z_$][\w$]*)\s*\.\s*getStatus\s*\(\s*\)\s*==\s*[\w.]*?(?P<from>[A-Z][A-Z0-9_]+)"
)
_UNKNOWN_FROM = "*"
_HTTP_METHOD = re.compile(r"RequestMethod\.(GET|POST|PUT|PATCH|DELETE)")
_STRING = re.compile(r"\"([^\"]*)\"")

_STRONG_FIELDS = {"NotNull", "NotBlank", "NotEmpty"}

# 只生产路径建模（PF-029）：src/test 下的迁移/守卫不是业务行为，会污染 state/guard 精度
_TEST_PATH_SEGMENTS = {"test", "tests", "testjava"}
_TEST_FILENAME = re.compile(r"(Test|Tests|IT|Spec)\.java$")
_IGNORED_DIRS = {"node_modules", "target", "build", "dist", ".git", ".venv", "out"}
_CALL_DEPTH = 2


def _route_args(text: str, start: int) -> tuple[str, int]:
    """从注解起始位置解析括号内参数，返回 (参数文本, 注解结束位置)。

    踩过的坑（PF-010）：无参注解（如 `@GetMapping`）后面紧跟 `@Operation(summary=...)`，
    旧实现无条件向后找 `(`，把下一行注解的参数当成了路由参数，路径变成中文注释。
    正确判据：括号与注解名之间只允许空白，且至多 1 个换行（兼容跨行但紧凑的写法）。
    """
    gap = 0
    i = start
    while i < len(text) and text[i] in " \t\r\n":
        if text[i] == "\n":
            gap += 1
            if gap > 1:
                return "", start
        i += 1
    if i >= len(text) or text[i] != "(":
        return "", start

    idx = i
    depth = 0
    while i < len(text):
        if text[i] == "(":
            depth += 1
        elif text[i] == ")":
            depth -= 1
            if depth == 0:
                return text[idx + 1 : i], i + 1
        i += 1
    return text[idx + 1 :], len(text)
def _path_of(args: str) -> str:
    match = re.search(r"(?:value|path)\s*=\s*\"([^\"]*)\"", args)
    if match:
        return match.group(1)
    match = _STRING.search(args)
    return match.group(1) if match else ""


def _join_path(prefix: str, path: str) -> str:
    if not prefix:
        return path if path.startswith("/") else "/" + path
    if not path:
        return prefix if prefix.startswith("/") else "/" + prefix
    return (prefix.rstrip("/") + "/" + path.lstrip("/")).replace("//", "/")


def _seed(text: str) -> str:
    out = [ch.upper() if ch.isascii() and ch.isalnum() else "-" for ch in text]
    value = "".join(out)
    while "--" in value:
        value = value.replace("--", "-")
    return value.strip("-") or "UNNAMED"


def _brace_block(text: str, open_index: int) -> tuple[int, int] | None:
    depth, i = 0, open_index
    while i < len(text):
        if text[i] == "{":
            depth += 1
        elif text[i] == "}":
            depth -= 1
            if depth == 0:
                return open_index, i + 1
        i += 1
    return None


class SpringAdapter:
    meta = AdapterMeta(
        name="spring",
        version="0.2.0",
        language="java",
        frameworks=["spring-boot", "spring-mvc", "spring-security"],
        capabilities=["http_route", "schema_def", "state_enum", "guard", "call_graph"],
        coverage={"http_route": 0.85, "schema_def": 0.8, "state_enum": 0.7, "guard": 0.75},
    )

    def extract(self, options: dict[str, Any]) -> dict[str, Any]:
        root = Path(options.get("root") or ".")
        repo_root = Path(options.get("repo_root") or root)
        commit = str(options.get("commit") or "")
        notes: list[str] = []

        java_files = self._java_sources(root, notes)
        if not java_files:
            notes.append(f"{root}: 未找到 .java 文件")

        units = self._parse_units(java_files, repo_root, notes)

        facts: list[dict] = []
        for unit in units:
            facts.extend(self._routes(unit, commit, notes))
        for unit in units:
            facts.extend(self._schemas(unit, commit))
        enum_specs = [s for s in (self._enum_spec(u, commit) for u in units) if s]

        handlers = [f["attrs"]["handler_ref"] for f in facts if f["kind"] == "http_route"]
        graph = self._call_graph(units)
        handler_evidence = self._handler_evidence(units, commit)

        for spec in enum_specs:
            for unit in units:
                found = self._transitions(unit, commit)
                for transition in found["transitions"]:
                    if transition not in spec["transitions"]:
                        spec["transitions"].append(transition)
                for ref in found["evidence"]:
                    if ref not in spec["evidence"]:
                        spec["evidence"].append(ref)

                for item in found["items"]:
                    # 源状态未知（*）不是守卫：没有 getStatus()==X 就没有可断言的前置条件。
                    # 旧实现把 *->Y 也当成 "state == *" 的 guard，直接产出 25 条假 guard（PF-030）。
                    if item["from"] == _UNKNOWN_FROM:
                        notes.append(
                            f"{item['host']} 的迁移 *->{item['to']} 源状态未知，不产生 GUARDS"
                        )
                        continue
                    targets = self._resolve_handlers(item["host"], graph, handlers, item["method"])
                    if not targets:
                        notes.append(
                            f"{item['host']} 的迁移 {item['from']}->{item['to']} 未找到调用它的接口，"
                            "GUARDS 边将缺失"
                        )
                    for handler, confidence in targets.items():
                        extra = handler_evidence.get(handler)
                        evidence = [item["evidence"]] + ([extra] if extra else [])
                        facts.append(
                            make_fact(
                                kind="guard",
                                evidence=evidence,
                                attrs={
                                    "guard_kind": "state",
                                    "expression": f"state == {item['from']}",
                                    "machine": spec["name"],
                                    "applies_to": handler,
                                    "transition": {"from": item["from"], "to": item["to"]},
                                    "host": item["host"],
                                },
                                id_seed=_seed(f"{handler}-{item['from']}-{item['to']}"),
                                node_type="event",
                                confidence=confidence,
                                source_symbol=item["host"],
                            )
                        )

        for spec in enum_specs:
            facts.append(
                make_fact(
                    kind="state_enum",
                    evidence=spec["evidence"],
                    attrs={
                        "enum": spec["name"],
                        "values": spec["values"],
                        "transitions": spec["transitions"],
                    },
                    id_seed=_seed(spec["name"]),
                    node_type="state",
                    confidence="medium",
                    source_symbol=spec["name"],
                )
            )
            if not spec["transitions"]:
                notes.append(f"未从代码中推导出 {spec['name']} 的状态迁移")

        return facts_document(
            self.meta,
            root=str(root),
            commit=commit,
            facts=facts,
            degraded={"missing_capabilities": [], "notes": notes} if notes else None,
        )

    # -- 解析单元 ---------------------------------------------------------
    @staticmethod
    def _rel(path: Path, root: Path) -> str:
        try:
            return path.resolve().relative_to(root.resolve()).as_posix()
        except (ValueError, OSError):
            return path.as_posix()

    def _java_sources(self, root: Path, notes: list[str]) -> list[Path]:
        """枚举生产代码的 .java（排除测试目录/测试类/构建产物）。

        注意：只检查**相对 root 的路径段**。用绝对路径会把
        `F:/AI4TESTS/tests/golden/...` 里的 `tests` 当成测试目录，导致全仓为空。
        """
        files: list[Path] = []
        skipped = 0
        root = root.resolve()
        for path in sorted(root.rglob("*.java")):
            if not path.is_file():
                continue
            try:
                relative = path.resolve().relative_to(root)
            except (ValueError, OSError):
                relative = path
            parts = {part.lower() for part in relative.parts[:-1]}
            if parts & _IGNORED_DIRS:
                continue
            if parts & _TEST_PATH_SEGMENTS or _TEST_FILENAME.search(relative.name):
                skipped += 1
                continue
            files.append(path)
        if skipped:
            notes.append(f"已排除 {skipped} 个测试文件（只建模生产路径）")
        return files

    def _parse_units(self, java_files: list[Path], repo_root: Path, notes: list[str]) -> list[dict]:
        units: list[dict] = []
        for path in java_files:
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                notes.append(f"{path.name}: 读取失败 {exc}")
                continue
            class_match = _CLASS.search(text)
            units.append(
                {
                    "path": path,
                    "rel": self._rel(path, repo_root),
                    "text": text,
                    "class": class_match.group(1) if class_match else path.stem,
                    "fields": {name: typ.split("<")[0].strip() for typ, name in _FIELD_DECL.findall(text)},
                    "methods": self._methods(text),
                }
            )
        return units

    @staticmethod
    def _methods(text: str) -> list[dict]:
        methods: list[dict] = []
        for match in _METHOD.finditer(text):
            block = _brace_block(text, text.find("{", match.end())) if text.find("{", match.end()) >= 0 else None
            if block is None:
                continue
            start, end = block
            if ";" in text[match.end() : start]:
                continue
            methods.append(
                {
                    "name": match.group(1),
                    "decl_start": match.start(),
                    "start": start,
                    "end": end,
                    "body": text[start:end],
                }
            )
        return methods

    @staticmethod
    def _host_of(methods: list[dict], index: int) -> dict | None:
        for method in methods:
            if method["start"] <= index < method["end"]:
                return method
        return None

    # -- 调用图 -----------------------------------------------------------
    def _call_graph(self, units: list[dict]) -> dict[str, set[str]]:
        known = {u["class"] for u in units}
        graph: dict[str, set[str]] = {}
        for unit in units:
            for method in unit["methods"]:
                callees: set[str] = set()
                for var, name in _INVOCATION.findall(method["body"]):
                    target_type = unit["fields"].get(var)
                    if target_type and target_type in known:
                        callees.add(f"{target_type}#{name}")
                for name in _THIS_CALL.findall(method["body"]):
                    callees.add(f"{unit['class']}#{name}")
                graph[f"{unit['class']}#{method['name']}"] = callees
        return graph

    def _resolve_handlers(
        self, host: str, graph: dict[str, set[str]], handlers: list[str], host_method: str
    ) -> dict[str, str]:
        resolved: dict[str, str] = {}
        for handler in handlers:
            if self._reaches(handler, host, graph):
                resolved[handler] = "high"
            elif handler.partition("#")[2] == host_method:
                # 同名兜底：Service.approve <- Controller.approve（命名约定，非调用证据）
                resolved[handler] = "medium"
        return resolved

    @staticmethod
    def _reaches(start: str, goal: str, graph: dict[str, set[str]], depth: int = _CALL_DEPTH) -> bool:
        if start == goal:
            return True
        frontier = {start}
        seen = {start}
        for _ in range(depth):
            nxt: set[str] = set()
            for node in frontier:
                nxt |= graph.get(node, set())
            if goal in nxt:
                return True
            nxt -= seen
            seen |= nxt
            frontier = nxt
        return False

    def _handler_evidence(self, units: list[dict], commit: str) -> dict[str, dict]:
        mapping: dict[str, dict] = {}
        for unit in units:
            for method in unit["methods"]:
                ref = f"{unit['class']}#{method['name']}"
                line = unit["text"][: method["decl_start"]].count("\n") + 1
                mapping[ref] = code_evidence(unit["rel"], line, commit, abs_path=unit["path"])
        return mapping

    # -- 路由 -------------------------------------------------------------
    def _routes(self, unit: dict, commit: str, notes: list[str]) -> list[dict]:
        text, rel, class_name = unit["text"], unit["rel"], unit["class"]
        facts: list[dict] = []
        class_match = _CLASS.search(text)
        if not class_match:
            return facts
        head = text[: class_match.start()]
        if "@RestController" not in head and "@Controller" not in head:
            return facts
        window = head[-800:]
        prefix = ""
        for match in _ROUTE.finditer(window):
            if match.group(1) != "Request":
                continue
            # 类级注解的 match 结束位置就是注解名末尾；_route_args 从那里往后看括号
            prefix = _path_of(_route_args(window, match.end())[0])
        class_auth_match = _AUTH.search(window)
        class_auth = class_auth_match.group(1) if class_auth_match else None

        for match in _ROUTE.finditer(text):
            if match.start() < class_match.start():
                continue
            args, end = _route_args(text, match.end())
            annotation_name = match.group(1)
            route_path = _path_of(args)
            # 无参注解（如裸 @GetMapping）是合法写法：路径为空，由类级 prefix 决定
            if annotation_name == "Request":
                http = _HTTP_METHOD.search(args)
                if not http:
                    notes.append(f"{class_name}: @RequestMapping 未声明 method，已跳过")
                    continue
                method = http.group(1)
            else:
                method = annotation_name.upper()

            tail = text[end : end + 400]
            sig = _METHOD.search(tail) or re.search(r"public\s+[^;{()]*?\b(\w+)\s*\(", tail)
            if not sig:
                notes.append(f"{class_name}: 无法定位 {method} {route_path} 的方法签名")
                continue
            method_name = sig.group(1)
            auth_match = _AUTH.search(tail[: sig.start()])
            auth = auth_match.group(1) if auth_match else class_auth
            params = tail[sig.end() - 1 : tail.find(")", sig.end()) + 1]
            request_type = None
            for token in re.findall(r"([\w.]+)\s+\w+", params):
                simple = token.rsplit(".", 1)[-1]
                if simple.endswith(("Request", "Dto", "DTO")):
                    request_type = simple
                    break

            line = text[: match.start()].count("\n") + 1
            evidence = [code_evidence(rel, line, commit, abs_path=unit["path"])]
            full_path = _join_path(prefix, route_path)
            seed = _seed(f"{method}-{full_path}")
            handler_ref = f"{class_name}#{method_name}"
            attrs = {
                "method": method,
                "path": full_path,
                "framework": "spring-mvc",
                "auth": auth,
                "handler_ref": handler_ref,
                "request_schema_ref": request_type,
                "declared_in": class_name,
            }
            if method in {"POST", "PUT", "PATCH", "DELETE"}:
                attrs["event_seed"] = seed
                attrs["event_title"] = handler_ref
            facts.append(
                make_fact(
                    kind="http_route",
                    evidence=evidence,
                    attrs=attrs,
                    id_seed=seed,
                    node_type="api",
                    confidence="high",
                    source_symbol=handler_ref,
                )
            )
            if auth:
                role = _ROLE.search(auth)
                facts.append(
                    make_fact(
                        kind="guard",
                        evidence=evidence,
                        attrs={
                            "guard_kind": "auth",
                            "expression": auth,
                            "applies_to": handler_ref,
                            "role": role.group(1) if role else None,
                        },
                        id_seed=seed,
                        node_type="event",
                        confidence="high",
                    )
                )
        return facts

    def _schemas(self, unit: dict, commit: str) -> list[dict]:
        text, rel = unit["text"], unit["rel"]
        facts: list[dict] = []
        for match in _DTO.finditer(text):
            name = match.group(1)
            body_start = text.find("{", match.end())
            if body_start < 0:
                continue
            body = text[body_start : body_start + 6000]
            fields: list[dict] = []
            for field in _FIELD.finditer(body):
                annos = field.group("annos") or ""
                entry: dict[str, Any] = {
                    "name": field.group("name"),
                    "type": " ".join(field.group("type").split()),
                }
                constraints = re.findall(r"@(\w+)", annos)
                if constraints:
                    entry["constraints"] = constraints[:6]
                if any(a in _STRONG_FIELDS for a in constraints):
                    entry["required"] = True
                fields.append(entry)
            if not fields:
                continue
            line = text[: match.start()].count("\n") + 1
            end_line = text[:body_start].count("\n") + 1
            facts.append(
                make_fact(
                    kind="schema_def",
                    evidence=[code_evidence(rel, line, commit, end_line, abs_path=unit["path"])],
                    attrs={"name": name, "origin": "dto", "fields": fields},
                    id_seed=_seed(name),
                    node_type="api",
                    confidence="high",
                    source_symbol=name,
                )
            )
        return facts

    def _enum_spec(self, unit: dict, commit: str) -> dict | None:
        text, rel = unit["text"], unit["rel"]
        match = _ENUM.search(text)
        if not match:
            return None
        name = match.group(1)
        block = _brace_block(text, match.end() - 1)
        if block is None:
            return None
        start, end = block
        body = text[start + 1 : end - 1].split(";", 1)[0]
        values = list(dict.fromkeys(re.findall(r"\b([A-Z][A-Z0-9_]{1,40})\b", body)))
        if not values:
            return None
        line = text[: match.start()].count("\n") + 1
        end_line = text[:end].count("\n") + 1
        return {
            "name": name,
            "values": values,
            "transitions": [],
            "evidence": [code_evidence(rel, line, commit, end_line, abs_path=unit["path"])],
        }

    def _transitions(self, unit: dict, commit: str) -> dict:
        """抽取状态迁移（规则 v2，PF-012）。

        v1 只认 `if (getStatus()==X) { setStatus(Y) }`，真实代码多为裸 `setStatus(Y)`，
        导致召回为 0。v2：
          - 同一方法内有 getStatus()==X 且 setStatus(Y) -> (X, Y)，high
          - 只有 setStatus(Y)、方法内无守卫 -> (*, Y)，medium（源状态未知，不猜）
        """
        text = unit["text"]
        transitions: list[dict] = []
        evidence: list[dict] = []
        items: list[dict] = []

        for method in unit["methods"]:
            body = method["body"]
            body_offset = method["start"]
            guards = list(_GET_STATUS_GUARD.finditer(body))
            for hit in _SET_STATUS_BARE.finditer(body):
                to_state = hit.group("to")
                target_var = hit.group("var")
                # 守卫必须作用在**同一个变量**上（PF-012 v3）：
                # 旧版只看"同方法内前面出现过 getStatus()==X"，会把 member.getStatus()
                # 的守卫错配到 loan.setStatus() 上，产生 25 条假 guard。
                guard = None
                for candidate in guards:
                    if candidate.start() < hit.start() and candidate.group("var") == target_var:
                        guard = candidate
                from_state = guard.group("from") if guard else _UNKNOWN_FROM
                confidence = "high" if guard else "medium"

                pair = {"from": from_state, "to": to_state}
                if pair not in transitions:
                    transitions.append(pair)

                line = text[: body_offset + hit.start()].count("\n") + 1
                ref = code_evidence(unit["rel"], line, commit, abs_path=unit["path"])
                if ref not in evidence:
                    evidence.append(ref)
                items.append(
                    {
                        "from": from_state,
                        "to": to_state,
                        "confidence": confidence,
                        "host": f"{unit['class']}#{method['name']}",
                        "method": method["name"],
                        "evidence": ref,
                    }
                )
        return {"transitions": transitions, "evidence": evidence, "items": items}
