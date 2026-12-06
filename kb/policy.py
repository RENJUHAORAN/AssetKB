"""放行策略：哪些码阻断、哪些临时降级/忽略（契约 §6）。"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from fnmatch import fnmatch
from pathlib import Path
from typing import Any

import yaml

from kb.model import ERROR_CODES, Violation

DEFAULT_FAIL_ON = {code for code in ERROR_CODES if code.startswith("E")}


@dataclass
class Policy:
    fail_on: set[str] = field(default_factory=lambda: set(DEFAULT_FAIL_ON))
    downgrade: list[dict[str, Any]] = field(default_factory=list)
    ignore: list[dict[str, Any]] = field(default_factory=list)
    thresholds: dict[str, Any] = field(default_factory=dict)
    raw: dict[str, Any] = field(default_factory=dict)

    @classmethod
    def load(cls, path: Path | None) -> "Policy":
        if path is None or not Path(path).is_file():
            return cls()
        data = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
        return cls(
            fail_on=set(data.get("fail_on") or DEFAULT_FAIL_ON),
            downgrade=list(data.get("downgrade") or []),
            ignore=list(data.get("ignore") or []),
            thresholds=dict(data.get("thresholds") or {}),
            raw=data,
        )

    # -- 判定 -------------------------------------------------------------
    def _downgraded(self, code: str, today: date) -> bool:
        for entry in self.downgrade:
            if entry.get("code") != code:
                continue
            until = entry.get("until")
            if until is None:
                return True
            try:
                return date.fromisoformat(str(until)) >= today
            except ValueError:
                return False
        return False

    def _ignored(self, code: str, subject_id: str) -> bool:
        for entry in self.ignore:
            if entry.get("code") != code:
                continue
            pattern = entry.get("subject_glob")
            if pattern and not fnmatch(subject_id, str(pattern)):
                continue
            return True
        return False

    def apply(self, violations: list[Violation], today: date | None = None) -> list[Violation]:
        today = today or date.today()
        kept: list[Violation] = []
        for item in violations:
            if self._ignored(item.code, item.subject_id):
                continue
            if item.severity == "error":
                blocking = item.code in self.fail_on and item.blocking
                if blocking and self._downgraded(item.code, today):
                    item.severity = "warning"
                    item.blocking = False
                    item.hint = (item.hint or "") + "（policy 临时降级）"
                else:
                    item.blocking = blocking
            kept.append(item)
        return kept
