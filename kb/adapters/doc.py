"""文档适配器：解析 md/html/word 需求文档 → doc_section facts。

支持格式：
  - .md  ：按 ## / ### 标题切分需求段，抽列表项 + "应当/必须/should/must" 语句
  - .html：按 <h1>~<h6> 切分，抽 <ul><li> / <ol><li>
  - .docx：按 Heading 样式切分，抽 List 样式段落（需 python-docx，可选依赖）

设计约束：
  - 确定性（P1）：同输入同输出，fact_id 由 sha1(evidence+attrs) 决定
  - 降级可感知（P6）：不支持的格式 / 缺验收条件 → degraded.notes 显式记录
  - 标题归一化（PF-026）：只取 [A-Za-z0-9_-]，去中文注解
"""
from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path
from typing import Any

from kb.adapters.base import AdapterMeta, facts_document, make_fact
from kb.model import sha256_hex

# 验收条件信号词（中英文）
_CRITERIA_SIGNALS = re.compile(r"应当|必须|需要|不允许|should\b|must\b|shall\b|不允许", re.IGNORECASE)

# 标题归一化：只保留 [A-Za-z0-9_-]，去中文注解（PF-026）
_NORMALIZE_RE = re.compile(r"[^A-Za-z0-9_-]+")


def _normalize_title(title: str) -> str:
    """标题归一化为 id_seed：去中文注解、大写、连字符化。"""
    text = _NORMALIZE_RE.sub("-", title or "").strip("-").upper()
    return text or "UNNAMED"


class DocAdapter:
    meta = AdapterMeta(
        name="doc",
        version="0.1.0",
        language="other",
        frameworks=["markdown", "html", "docx"],
        capabilities=["doc_section"],
        coverage={"doc_section": 1.0},
    )

    def extract(self, options: dict[str, Any]) -> dict[str, Any]:
        commit = str(options.get("commit") or "")
        repo_root = Path(options.get("repo_root") or ".")
        facts: list[dict] = []
        notes: list[str] = []

        for raw_path in options.get("files") or []:
            path = Path(raw_path)
            if not path.is_file():
                notes.append(f"{path}: 文件不存在")
                continue

            rel = self._rel(path, repo_root)
            suffix = path.suffix.lower()

            if suffix == ".md":
                facts.extend(self._parse_md(path, rel, notes))
            elif suffix in (".html", ".htm"):
                facts.extend(self._parse_html(path, rel, notes))
            elif suffix == ".docx":
                facts.extend(self._parse_docx(path, rel, notes))
            else:
                notes.append(f"{rel}: 不支持的格式 {suffix}（支持 .md/.html/.docx）")

        return facts_document(
            self.meta,
            root=str(repo_root),
            commit=commit,
            facts=facts,
            degraded={"missing_capabilities": [], "notes": notes} if notes else None,
        )

    # -- Markdown ---------------------------------------------------------
    def _parse_md(self, path: Path, rel: str, notes: list[str]) -> list[dict]:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            notes.append(f"{rel}: 读取失败 ({exc})")
            return []

        lines = text.splitlines()
        facts: list[dict] = []
        i = 0
        while i < len(lines):
            line = lines[i]
            # 匹配 ## 或 ### 标题（不匹配 # 一级标题，那通常是文档标题）
            match = re.match(r"^(#{2,3})\s+(.+)$", line)
            if not match:
                i += 1
                continue

            title = match.group(2).strip()
            heading_line = i + 1  # 1-indexed

            # 收集该标题下的内容，直到下一个同级或更高级标题
            level = len(match.group(1))
            criteria: list[str] = []
            i += 1
            while i < len(lines):
                next_match = re.match(r"^(#{1,3})\s+", lines[i])
                if next_match and len(next_match.group(1)) <= level:
                    break
                content = lines[i].strip()
                if content:
                    # 列表项
                    bullet = re.match(r"^[-*]\s+(.+)$", content)
                    if bullet:
                        criteria.append(bullet.group(1).strip())
                    elif _CRITERIA_SIGNALS.search(content):
                        # "应当/必须/should/must" 语句
                        criteria.append(content)
                i += 1

            if not criteria:
                notes.append(f"{rel}:{heading_line} 需求'{title}'缺验收条件")

            facts.append(self._make_fact(rel, heading_line, title, criteria))
        return facts

    # -- HTML -------------------------------------------------------------
    def _parse_html(self, path: Path, rel: str, notes: list[str]) -> list[dict]:
        try:
            text = path.read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            notes.append(f"{rel}: 读取失败 ({exc})")
            return []

        parser = _HtmlReqParser(rel, notes)
        parser.feed(text)
        parser.close()
        return parser.facts

    # -- Word (.docx) -----------------------------------------------------
    def _parse_docx(self, path: Path, rel: str, notes: list[str]) -> list[dict]:
        try:
            from docx import Document as DocxDocument  # type: ignore
        except ImportError:
            notes.append(f"{rel}: 未安装 python-docx，跳过 word 文档（pip install python-docx）")
            return []

        try:
            doc = DocxDocument(str(path))
        except Exception as exc:
            notes.append(f"{rel}: docx 解析失败 ({exc})")
            return []

        facts: list[dict] = []
        current_title: str | None = None
        current_line: int = 0
        criteria: list[str] = []

        for idx, para in enumerate(doc.paragraphs):
            style = (para.style.name or "") if para.style else ""
            text = para.text.strip()
            if not text:
                continue

            if style.startswith("Heading"):
                # 保存上一个需求段
                if current_title is not None:
                    if not criteria:
                        notes.append(f"{rel}:{current_line} 需求'{current_title}'缺验收条件")
                    facts.append(self._make_fact(rel, current_line, current_title, criteria))

                current_title = text
                current_line = idx + 1  # 1-indexed
                criteria = []
            elif style.startswith("List") and current_title is not None:
                criteria.append(text)
            elif _CRITERIA_SIGNALS.search(text) and current_title is not None:
                criteria.append(text)

        # 保存最后一个需求段
        if current_title is not None:
            if not criteria:
                notes.append(f"{rel}:{current_line} 需求'{current_title}'缺验收条件")
            facts.append(self._make_fact(rel, current_line, current_title, criteria))

        return facts

    # -- 公共 -------------------------------------------------------------
    def _make_fact(self, rel: str, line: int, title: str, criteria: list[str]) -> dict:
        seed = _normalize_title(title)
        return make_fact(
            kind="doc_section",
            evidence=[
                {
                    "ref_kind": "doc",
                    "file": rel,
                    "section": title,
                    "line": line,
                }
            ],
            attrs={
                "acceptance_criteria": criteria,
                "title": title,
            },
            id_seed=seed,
            node_type="requirement",
            confidence="high",  # 人工权威型，PF-006 允许
        )

    @staticmethod
    def _rel(path: Path, root: Path) -> str:
        try:
            return path.resolve().relative_to(root.resolve()).as_posix()
        except (ValueError, OSError):
            return path.as_posix()


# ---------------------------------------------------------------------------
# HTML 解析器：按 <h1>~<h6> 切分需求段，抽 <li> 列表项
# ---------------------------------------------------------------------------
class _HtmlReqParser(HTMLParser):
    def __init__(self, rel: str, notes: list[str]):
        super().__init__()
        self.rel = rel
        self.notes = notes
        self.facts: list[dict] = []
        self._current_title: str | None = None
        self._current_line: int = 0
        self._criteria: list[str] = []
        self._in_heading = False
        self._in_li = False
        self._heading_tag: str | None = None
        self._line_counter = 0

    def handle_starttag(self, tag: str, attrs):
        self._line_counter = self.getpos()[0]
        if tag in ("h2", "h3", "h4", "h5", "h6"):
            # h1 是文档标题，不作为需求段（与 md 解析跳过 # 一致）
            # 保存上一个需求段
            self._flush()
            self._in_heading = True
            self._heading_tag = tag
            self._current_title = ""
            self._current_line = self._line_counter
        elif tag == "li":
            self._in_li = True

    def handle_endtag(self, tag: str):
        if tag in ("h1", "h2", "h3", "h4", "h5", "h6"):
            self._in_heading = False
        elif tag == "li":
            self._in_li = False

    def handle_data(self, data: str):
        text = data.strip()
        if not text:
            return
        if self._in_heading and self._current_title is not None:
            self._current_title += text
        elif self._in_li and self._current_title is not None:
            self._criteria.append(text)
        elif self._current_title is not None and _CRITERIA_SIGNALS.search(text):
            self._criteria.append(text)

    def _flush(self):
        if self._current_title is not None:
            title = self._current_title.strip()
            if not title:
                self._current_title = None
                self._criteria = []
                return
            if not self._criteria:
                self.notes.append(f"{self.rel}:{self._current_line} 需求'{title}'缺验收条件")
            self.facts.append(
                make_fact(
                    kind="doc_section",
                    evidence=[
                        {
                            "ref_kind": "doc",
                            "file": self.rel,
                            "section": title,
                            "line": self._current_line,
                        }
                    ],
                    attrs={
                        "acceptance_criteria": self._criteria,
                        "title": title,
                    },
                    id_seed=_normalize_title(title),
                    node_type="requirement",
                    confidence="high",
                )
            )
        self._current_title = None
        self._criteria = []

    def close(self):
        super().close()
        self._flush()
