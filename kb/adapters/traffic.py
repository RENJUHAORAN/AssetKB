"""HAR 流量适配器：补静态抽取不到的接口，并为后续 oracle 提供素材。"""
from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from kb.adapters.base import AdapterMeta, facts_document, make_fact
from kb.model import sha256_hex

_ID_SEGMENT = re.compile(r"^(?:\d+|[0-9a-fA-F]{8,}|[0-9a-fA-F-]{16,})$")


def _normalize_path(url: str) -> str:
    parts = urlsplit(url)
    segments = [s for s in parts.path.split("/") if s != ""]
    normalized = ["{id}" if _ID_SEGMENT.match(s) else s for s in segments]
    return "/" + "/".join(normalized)


class TrafficAdapter:
    meta = AdapterMeta(
        name="traffic",
        version="0.1.0",
        language="other",
        frameworks=["har"],
        capabilities=["traffic_sample"],
        coverage={"traffic_sample": 1.0},
    )

    def extract(self, options: dict[str, Any]) -> dict[str, Any]:
        commit = str(options.get("commit") or "")
        repo_root = Path(options.get("repo_root") or ".")
        facts: list[dict] = []
        notes: list[str] = []

        for raw_path in options.get("files") or []:
            path = Path(raw_path)
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
                notes.append(f"{path.name}: 无法解析 HAR ({exc})")
                continue
            entries = ((doc.get("log") or {}).get("entries")) or []
            if not entries:
                notes.append(f"{path.name}: 没有 entries")
                continue
            rel = self._rel(path, repo_root)
            for entry in entries:
                request = entry.get("request") or {}
                response = entry.get("response") or {}
                url = str(request.get("url") or "")
                if not url:
                    continue
                method = str(request.get("method") or "GET").upper()
                normalized = _normalize_path(url)
                endpoint = f"{method} {normalized}"
                started = str(entry.get("startedDateTime") or "")
                sample_id = "cap-" + sha256_hex(f"{url}|{started}")[:16]
                facts.append(
                    make_fact(
                        kind="traffic_sample",
                        evidence=[
                            {
                                "ref_kind": "traffic",
                                "sample_id": sample_id,
                                "captured_at": started or "1970-01-01T00:00:00Z",
                                "endpoint": endpoint,
                                "note": rel,
                            }
                        ],
                        attrs={
                            "endpoint": endpoint,
                            "sample_id": sample_id,
                            "observed_status": int(response.get("status") or 0) or None,
                            "observed_fields": self._fields(response),
                        },
                        id_seed=re.sub(r"[^A-Za-z0-9]+", "-", endpoint).strip("-").upper(),
                        node_type="api",
                        confidence="medium",
                    )
                )
        return facts_document(
            self.meta,
            root=str(repo_root),
            commit=commit,
            facts=facts,
            degraded={"missing_capabilities": [], "notes": notes} if notes else None,
        )

    @staticmethod
    def _fields(response: dict) -> list[str]:
        text = ((response.get("content") or {}).get("text")) or ""
        if not text.strip().startswith("{"):
            return []
        try:
            payload = json.loads(text)
        except json.JSONDecodeError:
            return []
        if not isinstance(payload, dict):
            return []
        return [f"$.{key}" for key in sorted(payload)[:20]]

    @staticmethod
    def _rel(path: Path, root: Path) -> str:
        try:
            return path.resolve().relative_to(root.resolve()).as_posix()
        except (ValueError, OSError):
            return path.as_posix()
