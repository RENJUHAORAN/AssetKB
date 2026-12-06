"""重写 vue.py 的 sources 扫描与调用归属（PF-011 / PF-013 / PF-014）。

保持既有公共行为不变（ui_route / ui_locator 的产出格式），只修三处：
  - 统一排除 node_modules/dist/build 等目录，且跳过同名目录（PF-014）
  - 调用提取覆盖 .js/.ts（api 层），并用 import 图回填 page_route（PF-011）
  - 无法归属的 locator 写 degraded，不再静默（PF-013）
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import Any

from kb.adapters.base import AdapterMeta, code_evidence, facts_document, make_fact

_ROUTE_ENTRY = re.compile(
    r"path\s*:\s*['\"](?P<path>/[^'\"]*)['\"](?P<tail>.{0,160}?)component\s*:\s*"
    r"(?P<comp>\(\)\s*=>\s*import\(\s*['\"](?P<file>[^'\"]+)['\"]\s*\)|\w+)",
    re.S,
)
_TESTID = re.compile(r"""(?:data-testid|:data-testid)\s*=\s*["']([^"']+)["']""")
_ARIA = re.compile(r"""aria-label\s*=\s*["']([^"']+)["']""")
# 只取第一个字符串字面量作为 URL；`http.get('/loans', { params })` 里的对象参数忽略
# 调用参数：从 `(` 取到配对的 `)`（不跨越语句边界），再从中提取 URL 表达式。
# 之所以不直接匹配字面量：`axios.post('/orders/' + id + '/approve')` 是拼接写法，
# 只取第一个字面量会把 URL 截断成 `/orders/`。
_CALL = re.compile(
    r"""(?:axios|http|request|api)\s*\.\s*(get|post|put|patch|delete)\s*\((?P<args>[^;
]*)""",
    re.I,
)


def _extract_url_expression(args: str) -> str:
    """从调用参数里取出第一个「URL 表达式」，支持 `'a' + b + 'c'` 拼接。"""
    text = args.strip()
    pieces: list[str] = []
    index = 0
    while index < len(text):
        char = text[index]
        if char in "'\"`":
            quote = char
            end = index + 1
            while end < len(text) and text[end] != quote:
                if text[end] == "\\":
                    end += 2
                    continue
                end += 1
            pieces.append(text[index : min(end + 1, len(text))])
            index = end + 1
            continue
        if text.startswith(" + ", index) or text.startswith("+", index):
            pieces.append(" + ")
            index = text.index("+", index) + 1
            continue
        if char == ",":
            break
        if char == ")":
            break
        # 标识符 / 下标访问，作为“未知片段”保留
        if char.strip():
            end = index
            while end < len(text) and text[end] not in "',`)+":
                end += 1
            token = text[index:end].strip()
            if token:
                pieces.append(token)
            index = max(end, index + 1)
            continue
        index += 1
    return "".join(pieces).strip().rstrip(",")
_TEMPLATE_EXPR = re.compile(r"\$\{[^}]*\}")
_IMPORT = re.compile(r"""import\s+(?:[^'"]*?\s+from\s+)?['"]([^'"]+)['"]""")

# 审计可见的排除清单（PF-014：曾扫到 node_modules/decimal.js 这个"目录"）
IGNORED_DIRS = {
    "node_modules", "dist", "build", "target", ".git", ".venv", "venv",
    "__pycache__", "coverage", ".next", ".nuxt", "out",
}
SOURCE_SUFFIXES = (".vue", ".ts", ".js", ".jsx", ".tsx")


def _seed(text: str) -> str:
    out = [ch.upper() if ch.isascii() and ch.isalnum() else "-" for ch in text]
    value = "".join(out)
    while "--" in value:
        value = value.replace("--", "-")
    return value.strip("-") or "UNNAMED"


def _normalize_url(raw: str) -> str:
    text = raw.strip().strip("'\"`")
    if " + " in text:
        parts: list[str] = []
        for piece in text.split(" + "):
            item = piece.strip().strip("'\"")
            if not item:
                continue
            if item.startswith("/"):
                parts.append(item)
            elif re.fullmatch(r"[A-Za-z_$][\w$]*", item):
                parts.append("{id}")
            else:
                parts.append(item)
        text = "".join(parts)
    text = _TEMPLATE_EXPR.sub("{id}", text)
    text = re.sub(r"\?.*$", "", text)
    if not text.startswith("/"):
        text = "/" + text
    return re.sub(r"/{2,}", "/", text)


def iter_sources(root: Path) -> list[Path]:
    """枚举源码文件：排除依赖/产物目录，且只接受真实文件（跳过同名目录）。"""
    found: list[Path] = []
    for path in sorted(root.rglob("*")):
        if any(part in IGNORED_DIRS for part in path.parts):
            continue
        if not path.is_file():
            continue
        if path.suffix in SOURCE_SUFFIXES:
            found.append(path)
    return found


def _module_keys(module_ref: str) -> list[str]:
    """把 import 路径（@/api/loans、./api/loans.js）收敛成可比较的键。"""
    text = module_ref.strip().strip("'\"")
    text = re.sub(r"^@/", "", text)
    text = re.sub(r"^\.\.?/", "", text)
    text = re.sub(r"\.(js|ts|jsx|tsx|vue)$", "", text)
    keys = {text, text.rsplit("/", 1)[-1]}
    return [key for key in keys if key]


class VueAdapter:
    meta = AdapterMeta(
        name="vue",
        version="0.2.0",
        language="vue",
        frameworks=["vue3", "vue-router"],
        capabilities=["ui_route", "ui_locator", "ui_call"],
        coverage={"ui_route": 0.8, "ui_locator": 0.7, "ui_call": 0.75},
    )

    def extract(self, options: dict[str, Any]) -> dict[str, Any]:
        root = Path(options.get("root") or ".")
        repo_root = Path(options.get("repo_root") or root)
        commit = str(options.get("commit") or "")
        facts: list[dict] = []
        notes: list[str] = []

        sources = iter_sources(root)
        if not sources:
            notes.append(f"{root}: 未找到 .vue/.ts/.js 文件")

        texts: dict[Path, str] = {}
        for path in sources:
            try:
                texts[path] = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError) as exc:
                notes.append(f"{path.name}: 读取失败 {exc}")

        # 1) 路由
        page_by_component: dict[str, str] = {}
        page_by_file: dict[Path, str] = {}
        for path, text in texts.items():
            rel = self._rel(path, repo_root)
            for match in _ROUTE_ENTRY.finditer(text):
                route = match.group("path")
                component_raw = match.group("file") or match.group("comp")
                component = Path(component_raw).stem if component_raw else "Unknown"
                page_by_component[component] = route
                line = text[: match.start()].count("\n") + 1
                facts.append(
                    make_fact(
                        kind="ui_route",
                        evidence=[code_evidence(rel, line, commit, abs_path=path)],
                        attrs={"path": route, "component": component, "router": "vue-router", "file": rel},
                        id_seed=_seed(component),
                        node_type="page",
                        confidence="high",
                    )
                )
        # 把路由的形参替换成 {id} 形式，便于与前端调用归一化后的 URL 对齐
        for path in texts:
            if path.stem in page_by_component:
                route = page_by_component[path.stem]
                page_by_file[path] = re.sub(r":[A-Za-z_$][\w$]*", "{id}", route)

        # 2) import 图：模块名 -> 引用它的页面路由（PF-011）
        module_to_pages: dict[str, set[str]] = {}
        for path, text in texts.items():
            route = page_by_file.get(path)
            if not route:
                continue
            for module_ref in _IMPORT.findall(text):
                for key in _module_keys(module_ref):
                    module_to_pages.setdefault(key, set()).add(route)

        def page_for(path: Path) -> str | None:
            if path in page_by_file:
                return page_by_file[path]
            # api 模块文件（src/api/loans.js -> src/api/loans）：用仓库内相对路径参与匹配，
            # 不能用绝对路径（临时目录前缀会把真实模块名带歪）
            try:
                rel_path = path.resolve().relative_to(root.resolve()).as_posix()
            except (ValueError, OSError):
                rel_path = path.as_posix()
            for key in _module_keys(rel_path):
                pages = module_to_pages.get(key)
                if pages and len(pages) == 1:
                    return next(iter(pages))
            return None

        # 3) 定位器（仅 .vue）
        unattributed: dict[str, int] = {}
        for path, text in texts.items():
            if path.suffix != ".vue":
                continue
            rel = self._rel(path, repo_root)
            component = path.stem
            page_route = page_for(path)
            template = text.split("<template", 1)[-1]
            seen: set[str] = set()
            a11y_index = 0
            for regex, kind in ((_TESTID, "testid"), (_ARIA, "aria")):
                for match in regex.finditer(template):
                    value = match.group(1).strip()
                    if not value or value in seen or value.startswith(":"):
                        continue
                    seen.add(value)
                    line = text[: match.start()].count("\n") + 1
                    selector = (
                        f'[data-testid="{value}"]' if kind == "testid" else f'[aria-label="{value}"]'
                    )
                    if kind == "testid" and re.fullmatch(r"[A-Za-z0-9_-]+", value):
                        seed = _seed(value)
                    else:
                        a11y_index += 1
                        seed = _seed(f"{component}-A11Y-{a11y_index}")
                    if not page_route:
                        unattributed[component] = unattributed.get(component, 0) + 1
                    facts.append(
                        make_fact(
                            kind="ui_locator",
                            evidence=[code_evidence(rel, line, commit, abs_path=path)],
                            attrs={
                                "semantic_name": value,
                                "selector": selector,
                                "selector_kind": "testid" if kind == "testid" else "a11y",
                                "page_route": page_route,
                            },
                            id_seed=seed,
                            node_type="locator",
                            confidence="high" if (kind == "testid" and page_route) else "medium",
                        )
                    )

        # 4) 调用（覆盖 .js/.ts/.vue）
        unresolved_calls: list[str] = []
        for path, text in texts.items():
            rel = self._rel(path, repo_root)
            page_route = page_for(path)
            for match in _CALL.finditer(text):
                method = match.group(1).upper()
                url = _normalize_url(_extract_url_expression(match.group("args")))
                line = text[: match.start()].count("\n") + 1
                facts.append(
                    make_fact(
                        kind="ui_call",
                        evidence=[code_evidence(rel, line, commit, abs_path=path)],
                        attrs={
                            "url": url,
                            "method": method,
                            "page_route": page_route,
                            "from_component": path.stem,
                        },
                        id_seed=_seed(f"{method}-{url}"),
                        node_type="page",
                        confidence="high" if page_route else "low",
                    )
                )
                if not page_route:
                    unresolved_calls.append(f"{rel}: {method} {url}")

        if unattributed:
            detail = ", ".join(f"{name}×{count}" for name, count in sorted(unattributed.items()))
            notes.append(f"{sum(unattributed.values())} 个定位器无法归属页面（{detail}），LOCATES 边会缺失")
        if unresolved_calls:
            notes.append(
                f"{len(unresolved_calls)} 个前端调用无法关联页面（CALLS 边会缺失），"
                f"示例: {unresolved_calls[0]}"
            )

        return facts_document(
            self.meta,
            root=str(root),
            commit=commit,
            facts=facts,
            degraded={"missing_capabilities": [], "notes": notes} if notes else None,
        )

    @staticmethod
    def _rel(path: Path, root: Path) -> str:
        try:
            return path.resolve().relative_to(root.resolve()).as_posix()
        except (ValueError, OSError):
            return path.as_posix()
