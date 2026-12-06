"""locator 缺口静态探针：找出"可交互但没有稳定定位"的元素。

设计原则（与 docs/TESTID-GUIDE.md 对齐）：
  - 只报"需要稳定定位"的元素，不追求覆盖所有 div
  - 每条缺口必须给出可复核的理由（reason）与紧急度（urgency）
  - 建议的 testid 按命名规范生成，人只需 accept/reject

判据：
  候选 = <button|input|select|textarea|a> + 带 @click/@input 的元素 + [role=*]
  缺口 = 候选 - (有稳定定位的)
  稳定定位 = data-testid（字面量）| v-for 内且本元素唯一 | role+可访问名唯一 | label[for] | aria-label
"""
from __future__ import annotations

import csv
import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

from kb.adapters.vue import iter_sources

_TAG = re.compile(r"<(?P<tag>[a-zA-Z][\w-]*)(?P<attrs>(?:[^<>\"']|\"[^\"]*\"|'[^']*')*)>", re.S)
_ATTR = re.compile(r"""(?P<name>[:@]?[\w:-]+)(?:\s*=\s*(?P<value>"[^"]*"|'[^']*'|[^\s>]+))?""")
_ROUTE_ENTRY = re.compile(
    r"path\s*:\s*['\"](?P<path>/[^'\"]*)['\"](?P<tail>.{0,160}?)component\s*:\s*"
    r"(?P<comp>\(\)\s*=>\s*import\(\s*['\"](?P<file>[^'\"]+)['\"]\s*\)|\w+)",
    re.S,
)

_INTERACTIVE_TAGS = {"button", "input", "select", "textarea", "a"}
_CONTENT_CAPTURE = re.compile(r"\s*([^<>]+?)\s*(?=<|$)", re.S)
_ATTR_TEXT = re.compile(r"[^\w]+")



def _element_text(template: str, end_index: int, limit: int = 400) -> str:
    """取元素开始标签之后的可见文本（到下一个 `<` 为止，跨行）。"""
    tail = template[end_index : end_index + limit]
    match = _CONTENT_CAPTURE.match(tail)
    if not match:
        return ""
    raw = " ".join(match.group(1).split())
    # {{ expr }} 视为动态文案，保留占位
    raw = re.sub(r"\{\{\s*([\w$.]+)\s*\}\}", lambda m: "<" + m.group(1) + ">", raw)
    return raw.strip()




def _LABEL_FOR_PATTERN(ident: str) -> "re.Pattern[str]":
    """构造 `<label ... for="ident" ...>文字</label>` 的正则。

    单独成函数是因为转义引号在源码里极易被破坏（本工具自身就踩过两次）。
    """
    quote = "['\"]"
    return re.compile(
        r"<label\b[^>]*?\bfor\s*=\s*" + quote + re.escape(ident) + quote + r"[^>]*?>(.*?)</label>",
        re.S,
    )


def _label_for(template: str, attrs: dict[str, str]) -> str:
    """找 <label for="x">名字</label> 里的名字（表单控件的标准可访问名）。"""
    ident = attrs.get("id")
    if not ident:
        return ""
    pattern = _LABEL_FOR_PATTERN(ident)
    match = pattern.search(template)
    if not match:
        return ""
    return " ".join(re.sub(r"<[^>]+>", "", match.group(1)).split())


def _has_real_label(template: str, attrs: dict[str, str], start_index: int = -1) -> bool:
    """表单控件是否有"真"可访问名：label[for]、aria-label 或被 <label> 包裹（placeholder 不算）。"""
    if _label_for(template, attrs) or (attrs.get("aria-label") or "").strip():
        return True
    return bool(_implicit_label(template, start_index)) if start_index >= 0 else False


def _field_name(template: str, attrs: dict[str, str], start_index: int = -1) -> str:
    """表单控件名的推断顺序：label[for] > aria-label > name > id > v-model。

    注意：placeholder 与相邻文本**不是**可访问名（placeholder 会变、文本可能是示例值），
    用它们生成 testid 会得到 `books-randal-e-bryant` 这类垃圾（真实踩过）。
    """
    for getter in (
        lambda: _label_for(template, attrs),
        lambda: _implicit_label(template, start_index) if start_index >= 0 else "",
        lambda: attrs.get("aria-label", ""),
        lambda: attrs.get("name", ""),
        lambda: attrs.get("id", ""),
        lambda: attrs.get("v-model", ""),
    ):
        value = (getter() or "").strip()
        if value:
            return value
    return ""


def _implicit_label(template: str, start_index: int) -> str:
    """控件被 <label>...</label> 包裹时的隐式可访问名（取 label 内首个文本/span）。"""
    before = template[:start_index]
    open_label = before.rfind("<label")
    if open_label < 0:
        return ""
    # 必须还没闭合
    if before.rfind("</label>") > open_label:
        return ""
    inner = before[open_label:]
    text = re.sub(r"<[^>]+>", " ", inner)
    text = " ".join(text.split()).lstrip(">").strip()
    text = re.sub(r"\{\{.*?\}\}", "", text).strip()
    return text.rstrip("*").strip()


_ENUM_ALLOW = re.compile(r"kb-probe:allow-enum-testid\s+([A-Za-z_$][\w$.]*)")
# 判据：${x} 里的变量是"枚举派生命名"——形如 tab.value / option.value / status，而不是 index/i/idx/id/row.id
_ENUM_NAME = re.compile(r"(?:^|\.)(value|status|type|kind|level|category|code)$", re.I)
_INDEX_NAME = re.compile(r"(?:^|\.)(index|i|idx|key|id)$", re.I)


def _testid_is_enum_derived(expr: str) -> bool:
    """模板字符串 testid 是否「枚举派生」（取值来自常量枚举，而非索引/运行时 id）。

    规则：
      1. 只处理模板字符串（含 ${}）；
      2. 每个插值里取"主变量"（去掉 || / && 兜底与字面量后剩下的标识符）；
      3. 主变量名命中索引/id 名单 -> 判定为运行时派生，直接拒绝；
      4. 主变量名命中枚举名单（value/status/type/...），或**是单个标识符**（如常量数组元素 s）
         -> 视为枚举派生。单个标识符无法从语法上证明是枚举，交给 `kb-probe:allow-enum-testid`
         白名单兜底，这里从严：不做识别，避免放松后泛滥。
    """
    if "${" not in expr:
        return False
    fragments = re.findall(r"\$\{([^}]*)\}", expr)
    if not fragments:
        return False
    for fragment in fragments:
        head = fragment.split("||")[0].split("&&")[0].strip().strip("'\"")
        token = head.strip().strip("{").strip()
        if _INDEX_NAME.search(token):
            return False
        if _ENUM_NAME.search(token):
            continue
        return False
    return True


def _allow_named(template: str, index: int, testid: str) -> bool:
    """检查元素上方（5 行内）是否有 `kb-probe:allow-enum-testid <变量名>` 注释，
    且该变量名确实出现在 testid 表达式里（防止注释乱用）。"""
    head = template[max(0, index - 400) : index]
    tail_lines = head.splitlines()[-5:]
    for line in tail_lines:
        match = _ENUM_ALLOW.search(line)
        if not match:
            continue
        var = match.group(1)
        leaf = var.split(".")[-1]
        if leaf and leaf in testid:
            return True
    return False

@dataclass
class Candidate:
    page: str
    component: str
    file: str
    line: int
    tag: str
    attrs: dict[str, str]
    text: str
    in_vfor: bool
    reason: str = ""
    urgency: str = ""
    has_stable: bool = False
    suggested: str = ""


@dataclass
class ProbeResult:
    candidates: list[Candidate] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)

    @property
    def gaps(self) -> list[Candidate]:
        return [c for c in self.candidates if not c.has_stable]

    def summary(self) -> dict[str, int]:
        gaps = self.gaps
        return {
            "candidates": len(self.candidates),
            "stable": len(self.candidates) - len(gaps),
            "gaps": len(gaps),
            "P0": sum(1 for c in gaps if c.urgency == "P0"),
            "P1": sum(1 for c in gaps if c.urgency == "P1"),
            "P2": sum(1 for c in gaps if c.urgency == "P2"),
        }


def _pages_by_component(root: Path) -> dict[str, str]:
    mapping: dict[str, str] = {}
    for path in iter_sources(root):
        if path.suffix not in {".js", ".ts"}:
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for match in _ROUTE_ENTRY.finditer(text):
            raw = match.group("file") or match.group("comp")
            if raw:
                mapping[Path(raw).stem] = match.group("path")
    return mapping


def _line_of(text: str, index: int) -> int:
    return text[:index].count("\n") + 1


def _parse_attrs(raw: str) -> dict[str, str]:
    attrs: dict[str, str] = {}
    for match in _ATTR.finditer(raw):
        name = match.group("name")
        value = match.group("value") or ""
        attrs[name] = value.strip("'\"")
    return attrs


def _template_region(text: str) -> tuple[str, int]:
    start = text.find("<template")
    if start < 0:
        return "", 0
    end = text.rfind("</template>")
    end = len(text) if end < 0 else end
    return text[start:end], start


def _vfor_depth(template: str) -> list[tuple[int, int]]:
    """返回 v-for 包裹的文本区间（按 `<tag ...>` 到对应闭合标签，粗略但够用）。"""
    spans: list[tuple[int, int]] = []
    for match in _TAG.finditer(template):
        attrs = _parse_attrs(match.group("attrs"))
        if "v-for" not in attrs:
            continue
        tag = match.group("tag")
        close = template.find(f"</{tag}", match.end())
        spans.append((match.start(), len(template) if close < 0 else close))
    return spans


# 中文元素名 -> 英文语义（生成可读、可 grep 的 testid）
# 未收录的中文回退为 hash 后缀，绝不丢成 "el"
_CN_SLUG = {
    "新增": "create", "新建": "create", "添加": "add", "编辑": "edit", "删除": "delete",
    "详情": "detail", "查看": "view", "保存": "save", "提交": "submit", "取消": "cancel",
    "关闭": "close", "关闭提示": "close-toast", "查询": "search", "搜索": "search",
    "刷新": "refresh", "还书": "return", "续借": "renew", "借书": "borrow",
    "确定": "confirm", "重置": "reset", "导出": "export", "全部": "all",
    "在借": "borrowed", "逾期": "overdue", "已归还": "returned",
    "书名": "title", "作者": "author", "会员": "member", "图书": "book",
}
_ASCII_WORD = re.compile(r"[a-zA-Z][\w-]*")


def _slug(value: str) -> str:
    """把元素名转成稳定 testid 片段：英文直接小写，中文查表，其余回退短哈希。"""
    text = (value or "").strip()
    if not text:
        return ""
    words = _ASCII_WORD.findall(text)
    if words:
        return "-".join(word.lower() for word in words)
    for cn, en in _CN_SLUG.items():
        if cn in text:
            return en
    return "el-" + hashlib.sha1(text.encode("utf-8")).hexdigest()[:6]


def probe(root: Path) -> ProbeResult:
    root = Path(root)
    result = ProbeResult()
    suggested_seen: dict[str, int] = {}
    pages = _pages_by_component(root)

    for path in iter_sources(root):
        if path.suffix != ".vue":
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            result.errors.append(f"{path.name}: {exc}")
            continue
        component = path.stem
        page = pages.get(component, "")
        rel = path.relative_to(root).as_posix()

        template, offset = _template_region(text)
        if not template:
            continue
        vfor_spans = _vfor_depth(template)

        # 先统计"可访问名唯一性"：同 (tag, text) 出现多次 => 不能用 role+name 定位
        name_counts: dict[tuple[str, str], int] = {}
        parsed: list[tuple[re.Match, str, dict[str, str]]] = []
        for match in _TAG.finditer(template):
            tag = match.group("tag").lower()
            attrs = _parse_attrs(match.group("attrs"))
            parsed.append((match, tag, attrs))
            if tag in _INTERACTIVE_TAGS:
                label = (attrs.get("aria-label") or attrs.get("title") or "").strip()
                if not label:
                    label = _element_text(template, match.end())
                if label:
                    key = (tag, label)
                    name_counts[key] = name_counts.get(key, 0) + 1

        for match, tag, attrs in parsed:
            is_clickable = any(k in attrs for k in ("@click", "v-on:click", "@input", "v-model"))
            is_role = any(k == "role" for k in attrs)
            if tag not in _INTERACTIVE_TAGS and not is_clickable:
                # 只有"可交互的非标准元素"才算候选；带 role 的容器（dialog/region）不算交互点
                continue

            candidate = Candidate(
                page=page or f"(unrouted:{component})",
                component=component,
                file=rel,
                line=_line_of(text, offset + match.start()),
                tag=match.group("tag"),
                attrs=attrs,
                text="",
                in_vfor=any(start <= match.start() < end for start, end in vfor_spans),
            )

            testid = attrs.get("data-testid") or attrs.get(":data-testid")
            if testid:
                dynamic = "${" in testid or testid.startswith("'") or "+" in testid
                if dynamic and _allow_named(text, match.start(), testid):
                    candidate.has_stable = True
                    candidate.reason = "枚举派生 testid（已白名单），取值可穷举"
                    result.candidates.append(candidate)
                    continue
                if dynamic and _testid_is_enum_derived(testid):
                    candidate.has_stable = True
                    candidate.reason = "枚举派生 testid（取值来自业务枚举），可穷举定位"
                    result.candidates.append(candidate)
                    continue
                if dynamic:
                    candidate.reason = "data-testid 为动态表达式（索引/运行时 id 派生），测试不可静态定位"
                    candidate.urgency = "P0"
                else:
                    candidate.has_stable = True
                    result.candidates.append(candidate)
                    continue
            else:
                label = (attrs.get("aria-label") or attrs.get("title") or "").strip()
                if tag in {"input", "select", "textarea"}:
                    label = _field_name(template, attrs, match.start()) or attrs.get("placeholder", "").strip()
                elif not label:
                    label = _element_text(template, match.end())
                candidate.text = label

                is_field = tag in {"input", "select", "textarea"}
                if tag not in _INTERACTIVE_TAGS:
                    candidate.reason = f"<{candidate.tag}> 充当可交互元素，无 role 也无 testid"
                    candidate.urgency = "P0"
                elif is_field and candidate.in_vfor:
                    candidate.reason = "v-for 内重复表单控件，需 testid + 行限定"
                    candidate.urgency = "P0"
                elif is_field:
                    if _has_real_label(template, attrs, match.start()):
                        candidate.has_stable = True
                        candidate.reason = "label[for]/aria-label 已关联，可用 getByLabel 定位"
                        result.candidates.append(candidate)
                        continue
                    candidate.reason = f"<{tag}> 无 label[for]/aria-label，也无 testid"
                    candidate.urgency = "P1"
                elif candidate.in_vfor:
                    candidate.reason = "v-for 内重复元素，需 testid + 行限定"
                    candidate.urgency = "P0"
                elif label and name_counts.get((tag, label), 0) <= 1:
                    # 唯一 + 有可访问名 => 可用 getByRole，不必补 testid
                    candidate.has_stable = True
                    candidate.reason = "role/text 唯一，可用 getByRole 定位"
                    result.candidates.append(candidate)
                    continue
                elif label:
                    candidate.reason = f"同页存在多个 <{tag}>'{label}'，名字不唯一"
                    candidate.urgency = "P1"
                else:
                    candidate.reason = f"<{tag}> 无可访问名，也无 testid"
                    candidate.urgency = "P1"

            # 建议 testid：优先元素文本（人可读），其次 name/id，最后退回标签名；同类去重加序号
            basis = label or candidate.attrs.get("name") or candidate.attrs.get("id") or ""
            suffix = _slug(basis) if basis else ("row-" + _slug(candidate.tag) if candidate.in_vfor else _slug(candidate.tag))
            prefix = _slug(page.strip("/") or component)
            base_name = f"{prefix}-{suffix}"
            count = suggested_seen.get(base_name, 0) + 1
            suggested_seen[base_name] = count
            candidate.suggested = base_name if count == 1 else f"{base_name}-{count}"
            result.candidates.append(candidate)

    result.candidates.sort(key=lambda c: (c.urgency or "ZZ", c.page, c.line))
    return result


FIELDS = ["page", "component", "element", "line", "kind", "reason", "urgency", "suggested_testid", "file"]


def write_csv(result: ProbeResult, out: Path) -> Path:
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDS)
        writer.writeheader()
        for candidate in result.gaps:
            writer.writerow(
                {
                    "page": candidate.page,
                    "component": candidate.component,
                    "element": candidate.tag,
                    "line": candidate.line,
                    "kind": "vfor" if candidate.in_vfor else ("custom" if candidate.tag.lower() not in _INTERACTIVE_TAGS else "native"),
                    "reason": candidate.reason,
                    "urgency": candidate.urgency,
                    "suggested_testid": candidate.suggested,
                    "file": candidate.file,
                }
            )
    return out
