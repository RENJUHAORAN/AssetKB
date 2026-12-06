"""oracle 编译器与判定器（O1 assert）。

设计红线（唯一不能让步的地方）：
  1. oracle 表达式**绝不**用 eval/exec 执行原始字符串。
     先用 ast 解析，逐节点对照白名单，不合规直接抛 OracleCompileError。
  2. 编译失败 = 阻断（E012），**绝不兜底成 pass**。
  3. 判定结果四态：pass / fail / error / skip，error 不计入失败率。

允许的语法子集：
  常量      数字、字符串、True/False/None、列表、元组、字典
  比较      == != > >= < <= in "not in" is "is not"
  逻辑      and or not
  JSONPath  $.a.b[0]、$[0]、$.a[-1]
  函数      len abs any all lower upper startswith endswith
  运算      + - * / %（数值与字符串拼接）

禁止：import、__dunder__、属性访问（除白名单）、下标任意表达式、
      lambda、推导式、赋值、f-string、非白名单函数调用。
"""
from __future__ import annotations

import ast
import json
import re
from dataclasses import dataclass, field
from typing import Any

# ---------------------------------------------------------------------------
# 错误码（与 model.ERROR_CODES 对齐；此处单独定义避免循环导入）
# ---------------------------------------------------------------------------
E012 = "E012"  # ORAC_COMPILE_FAILED

ALLOWED_FUNCS = {
    "len": len,
    "abs": abs,
    "any": any,
    "all": all,
    "lower": lambda value: str(value).lower(),
    "upper": lambda value: str(value).upper(),
    "startswith": lambda value, prefix: str(value).startswith(str(prefix)),
    "endswith": lambda value, suffix: str(value).endswith(str(suffix)),
}

_BANNED_NODES = (
    ast.Import,
    ast.ImportFrom,
    ast.Lambda,
    ast.ListComp,
    ast.SetComp,
    ast.DictComp,
    ast.GeneratorExp,
    ast.Assign,
    ast.AugAssign,
    ast.AnnAssign,
    ast.JoinedStr,       # f-string
    ast.Await,
    ast.Yield,
    ast.YieldFrom,
    ast.NamedExpr,
    ast.Delete,
    ast.Global,
    ast.Nonlocal,
    ast.With,
    ast.Try,
    ast.Raise,
    ast.Assert,
)


# ---------------------------------------------------------------------------
# JSONPath 预处理
#   Python 语法里 `$.a.b` 不是合法表达式，必须先改写成合法标识符，
#   再交给 ast 解析。改写后用映射表找回原文，保证报错信息可读。
# ---------------------------------------------------------------------------
_PATH_TOKEN = re.compile(
    r"\$(?:\.[A-Za-z_][A-Za-z0-9_]*"      # .field
    r"|\[-?\d+\]"                        # [-1] / [0]
    r"|\['[^']*'\]"                      # ['key']
    r")+"
)
_PATH_MARK = "__jsonpath_{}__"


def _rewrite_paths(expr: str) -> tuple[str, dict[str, str]]:
    """把表达式里的 `$.a.b[0]` 换成 __jsonpath_N__ 占位，返回 (改写后, {占位: 原路径})。

    安全性：路径段不允许以 `__` 开头（防 `$.state.__class__` 这类 dunder 访问
    被吞进路径里绕过白名单）。
    """
    mapping: dict[str, str] = {}

    def replace(match: "re.Match[str]") -> str:
        path = match.group(0)
        for token in _parse_jsonpath(path):
            if isinstance(token, str) and token.startswith("__"):
                raise OracleCompileError(f"路径段禁止 dunder: {token}", expr)
        token = _PATH_MARK.format(len(mapping))
        mapping[token] = path
        return token

    return _PATH_TOKEN.sub(replace, expr), mapping


class OracleCompileError(ValueError):
    """表达式不合规。message 里带 code=E012，便于上层统一处理。"""

    code = E012

    def __init__(self, reason: str, expr: str) -> None:
        self.reason = reason
        self.expr = expr
        super().__init__(f"[{E012}] {reason} | expr={expr!r}")


class OracleEvalError(RuntimeError):
    """编译通过但运行时出错（如除零、类型不匹配）。→ 判定为 error，不是 fail。"""


# ---------------------------------------------------------------------------
# JSONPath
# ---------------------------------------------------------------------------
_JSONPATH_HEAD = "$"


def _parse_jsonpath(text: str) -> list[str | int]:
    """把 `$.a.b[0].c` 解析成 ['a','b',0,'c']。非法返回空列表。"""
    text = text.strip()
    if not text.startswith(_JSONPATH_HEAD):
        return []
    rest = text[1:]
    tokens: list[str | int] = []
    index = 0
    while index < len(rest):
        char = rest[index]
        if char == ".":
            index += 1
            start = index
            while index < len(rest) and (rest[index].isalnum() or rest[index] == "_"):
                index += 1
            if start == index:
                return []
            tokens.append(rest[start:index])
        elif char == "[":
            end = rest.find("]", index)
            if end < 0:
                return []
            inner = rest[index + 1 : end].strip().strip("'\"")
            try:
                tokens.append(int(inner))
            except ValueError:
                if not inner:
                    return []
                tokens.append(inner)
            index = end + 1
        else:
            return []
    return tokens


def resolve_path(payload: Any, tokens: list[str | int]) -> Any:
    current = payload
    for token in tokens:
        if isinstance(token, int):
            if not isinstance(current, (list, tuple)):
                raise OracleEvalError(f"下标 {token} 用在非数组上")
            if not (-len(current) <= token < len(current)):
                raise OracleEvalError(f"下标越界 {token}（长度 {len(current)}）")
            current = current[token]
        else:
            if not isinstance(current, dict):
                raise OracleEvalError(f"字段 {token} 用在非对象上")
            if token not in current:
                raise OracleEvalError(f"字段不存在: {token}")
            current = current[token]
    return current


# ---------------------------------------------------------------------------
# AST 白名单校验 + 编译
# ---------------------------------------------------------------------------
@dataclass
class CompiledOracle:
    source: str
    tree: ast.Expression
    paths: list[str] = field(default_factory=list)
    path_map: dict[str, str] = field(default_factory=dict)

    def evaluate(self, payload: Any) -> bool:
        value = _eval_node(self.tree.body, payload, self.path_map)
        return bool(value)


def _collect_paths(node: ast.AST, found: list[str]) -> None:
    for child in ast.walk(node):
        if isinstance(child, ast.Constant) and isinstance(child.value, str):
            if child.value.startswith(_JSONPATH_HEAD) and _parse_jsonpath(child.value):
                found.append(child.value)


def compile_oracle(expr: str) -> CompiledOracle:
    """把 assert 表达式编译为可求值的对象。不合规抛 OracleCompileError。"""
    if not isinstance(expr, str) or not expr.strip():
        raise OracleCompileError("表达式为空", str(expr))

    rewritten, path_map = _rewrite_paths(expr)
    try:
        tree = ast.parse(rewritten, mode="eval")
    except SyntaxError as exc:
        raise OracleCompileError(f"语法错误: {exc.msg}", expr) from exc

    for node in ast.walk(tree):
        if isinstance(node, _BANNED_NODES):
            raise OracleCompileError(f"禁止的语法: {type(node).__name__}", expr)
        if isinstance(node, ast.Attribute):
            raise OracleCompileError("禁止属性访问（.）", expr)
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            raise OracleCompileError("禁止 import", expr)
        if isinstance(node, ast.Name):
            # JSONPath 占位符必须先放行（它们形如 __jsonpath_0__）
            if node.id in path_map:
                continue
            if node.id.startswith("__") or node.id in {"eval", "exec", "open", "getattr", "setattr", "globals", "locals", "compile", "input", "breakpoint"}:
                raise OracleCompileError(f"禁止的标识符: {node.id}", expr)
            # 白名单函数名只允许出现在 Call.func 位置（由 ast.Call 分支校验）
            if node.id in ALLOWED_FUNCS:
                continue
            if node.id not in {"True", "False", "None"}:
                raise OracleCompileError(f"未定义的标识符: {node.id}", expr)
        if isinstance(node, ast.Call):
            if not isinstance(node.func, ast.Name):
                raise OracleCompileError("只允许调用白名单函数", expr)
            if node.func.id not in ALLOWED_FUNCS:
                raise OracleCompileError(f"非白名单函数: {node.func.id}", expr)
            if node.keywords:
                raise OracleCompileError("禁止关键字参数", expr)
        if isinstance(node, ast.Subscript):
            # 路径已改写成占位标识符，此处不应再出现下标
            raise OracleCompileError("禁止下标访问（请用 JSONPath 写法 $.a[0]）", expr)

    # 路径已改写成占位符，直接从 path_map 取审计用的路径列表
    return CompiledOracle(
        source=expr,
        tree=tree,
        paths=sorted(set(path_map.values())),
        path_map=path_map,
    )


def _eval_node(node: ast.AST, payload: Any, path_map: dict[str, str] | None = None) -> Any:
    path_map = path_map or {}
    if isinstance(node, ast.Constant):
        value = node.value
        if isinstance(value, str) and value.startswith(_JSONPATH_HEAD):
            tokens = _parse_jsonpath(value)
            if tokens:
                return resolve_path(payload, tokens)
            return payload if value == _JSONPATH_HEAD else value
        return value

    if isinstance(node, ast.Name):
        if node.id in path_map:
            return resolve_path(payload, _parse_jsonpath(path_map[node.id]))
        return {"True": True, "False": False, "None": None}[node.id]

    if isinstance(node, ast.List):
        return [_eval_node(item, payload, path_map) for item in node.elts]

    if isinstance(node, ast.Tuple):
        return tuple(_eval_node(item, payload, path_map) for item in node.elts)

    if isinstance(node, ast.Dict):
        return {
            _eval_node(key, payload, path_map): _eval_node(value, payload, path_map)
            for key, value in zip(node.keys, node.values)
        }

    if isinstance(node, ast.UnaryOp):
        operand = _eval_node(node.operand, payload, path_map)
        if isinstance(node.op, ast.Not):
            return not operand
        if isinstance(node.op, ast.USub):
            return -operand
        if isinstance(node.op, ast.UAdd):
            return +operand
        raise OracleEvalError("不支持的一元运算")

    if isinstance(node, ast.BoolOp):
        values = [_eval_node(item, payload, path_map) for item in node.values]
        if isinstance(node.op, ast.And):
            return all(values)
        return any(values)

    if isinstance(node, ast.BinOp):
        left = _eval_node(node.left, payload, path_map)
        right = _eval_node(node.right, payload, path_map)
        try:
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if isinstance(node.op, ast.Div):
                return left / right
            if isinstance(node.op, ast.Mod):
                return left % right
        except Exception as exc:  # noqa: BLE001 - 转成 OracleEvalError
            raise OracleEvalError(f"运算失败: {exc}") from exc
        raise OracleEvalError("不支持的二元运算")

    if isinstance(node, ast.Compare):
        left = _eval_node(node.left, payload, path_map)
        for op, comparator in zip(node.ops, node.comparators):
            right = _eval_node(comparator, payload, path_map)
            left = _apply_compare(op, left, right)
            if not left:
                return False
        return True

    if isinstance(node, ast.Call):
        func = ALLOWED_FUNCS[node.func.id]  # 已在编译期校验
        args = [_eval_node(arg, payload, path_map) for arg in node.args]
        try:
            return func(*args)
        except Exception as exc:  # noqa: BLE001
            raise OracleEvalError(f"{node.func.id}() 调用失败: {exc}") from exc

    if isinstance(node, ast.Subscript):
        # $[0]：对 payload 本身取下标
        index = _eval_node(node.slice, payload, path_map)
        try:
            return payload[index]
        except Exception as exc:  # noqa: BLE001
            raise OracleEvalError(f"下标取值失败: {exc}") from exc

    raise OracleEvalError(f"不支持的节点: {type(node).__name__}")


def _apply_compare(op: ast.cmpop, left: Any, right: Any) -> bool:
    if isinstance(op, ast.Eq):
        return left == right
    if isinstance(op, ast.NotEq):
        return left != right
    if isinstance(op, ast.Gt):
        return left > right
    if isinstance(op, ast.GtE):
        return left >= right
    if isinstance(op, ast.Lt):
        return left < right
    if isinstance(op, ast.LtE):
        return left <= right
    if isinstance(op, ast.In):
        return left in right
    if isinstance(op, ast.NotIn):
        return left not in right
    if isinstance(op, ast.Is):
        return left is right
    if isinstance(op, ast.IsNot):
        return left is not right
    raise OracleEvalError("不支持的比较运算")


# ---------------------------------------------------------------------------
# 四态判定
# ---------------------------------------------------------------------------
PASS = "pass"
FAIL = "fail"
ERROR = "error"
SKIP = "skip"
RESULTS = (PASS, FAIL, ERROR, SKIP)


@dataclass
class OracleResult:
    oracle_id: str
    result: str
    message: str = ""
    expected: str = ""
    actual: str = ""
    evidence: dict = field(default_factory=dict)
    trace: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return {
            "oracle_id": self.oracle_id,
            "result": self.result,
            "message": self.message,
            "expected": self.expected,
            "actual": self.actual,
            "evidence": self.evidence,
            "trace": self.trace,
        }

    def render(self) -> str:
        """三段式失败信息（期望 / 实际 / 证据 + 溯源）。"""
        lines = [f"{self.oracle_id}  {self.result.upper()}"]
        if self.message:
            lines.append(f"  说明: {self.message}")
        if self.expected:
            lines.append(f"  期望: {self.expected}")
        if self.actual:
            lines.append(f"  实际: {self.actual}")
        if self.evidence:
            lines.append(f"  证据: {self.evidence.get('endpoint', '')} -> {self.evidence.get('status', '')}".rstrip(" ->"))
        if self.trace:
            lines.append("  溯源: " + " -> ".join(self.trace))
        return "\n".join(lines)


def evaluate_oracle(
    oracle_id: str,
    expression: str,
    payload: Any,
    *,
    message: str = "",
    evidence: dict | None = None,
    trace: list[str] | None = None,
) -> OracleResult:
    """执行一条 assert oracle，返回四态结果。

    - 编译失败 → ERROR（上层应按 E012 阻断，而不是当作 fail）
    - 求值抛错 → ERROR
    - 结果 False → FAIL
    - 结果 True → PASS
    """
    base = {
        "oracle_id": oracle_id,
        "expected": expression,
        "evidence": evidence or {},
        "trace": trace or [],
    }
    try:
        compiled = compile_oracle(expression)
    except OracleCompileError as exc:
        return OracleResult(result=ERROR, message=str(exc), **base)

    try:
        ok = compiled.evaluate(payload)
    except OracleEvalError as exc:
        return OracleResult(result=ERROR, message=str(exc), actual=f"求值失败: {exc}", **base)

    actual = _describe(compiled, payload)
    if ok:
        return OracleResult(result=PASS, message=message, actual=actual, **base)
    return OracleResult(result=FAIL, message=message, actual=actual, **base)


def _describe(compiled: CompiledOracle, payload: Any) -> str:
    """把表达式里引用到的 JSONPath 求值结果写出来，便于定位。"""
    parts: list[str] = []
    for path in compiled.paths:
        try:
            value = resolve_path(payload, _parse_jsonpath(path))
            parts.append(f"{path} = {json.dumps(value, ensure_ascii=False)}")
        except OracleEvalError as exc:
            parts.append(f"{path} = <{exc}>")
    return "; ".join(parts)


def skip_oracle(oracle_id: str, reason: str) -> OracleResult:
    """前置条件不满足时不判定。"""
    return OracleResult(oracle_id=oracle_id, result=SKIP, message=reason)


def render_cache_entry(oracle_id: str, expression: str) -> str:
    """编译产物的可审计快照（写 .kb/cache/oracle/<id>.json）。"""
    compiled = compile_oracle(expression)
    return json.dumps(
        {
            "oracle_id": oracle_id,
            "source": compiled.source,
            "paths": compiled.paths,
            "ast": ast.dump(compiled.tree, annotate_fields=False, include_attributes=False)[:500],
        },
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )
