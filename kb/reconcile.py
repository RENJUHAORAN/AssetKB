"""reconcile 的安全写回：只做"标记"，永不删除（契约 §5.4）。"""
from __future__ import annotations

from datetime import date, datetime, timezone
from pathlib import Path
from typing import Iterable

import yaml

from kb.loader import SpecData, load_yaml_file
from kb.model import NODE_KEY_ORDER, node_hash, ordered


def apply_fixes(
    *,
    root: Path,
    spec: SpecData,
    orphan_ids: Iterable[str],
    review_ids: Iterable[str] = (),
    today: str | None = None,
    now: str | None = None,
) -> int:
    """把 ORPHAN 标 deprecated、给需要复核的节点补 review；返回改动条数。

    刻意不做的事：删除节点、改写 STALE 的 content_hash（那会掩盖漂移）。
    内容真正更新必须走 `kb build --write`。
    """
    orphan = set(orphan_ids)
    review = set(review_ids) - orphan
    if not orphan and not review:
        return 0

    today = today or date.today().isoformat()
    now = now or datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")

    by_file: dict[str, list] = {}
    for item in spec.nodes:
        if item.id in orphan or item.id in review:
            by_file.setdefault(item.path, []).append(item)

    changed = 0
    for rel, items in by_file.items():
        path = Path(root) / rel
        if not path.is_file():
            continue
        document = load_yaml_file(path) or {}
        node_map = {n.get("id"): n for n in document.get("nodes") or [] if isinstance(n, dict)}
        touched = False
        for item in items:
            node = node_map.get(item.id)
            if node is None:
                continue
            if item.id in orphan:
                node["status"] = "deprecated"
                node["valid_to"] = today
            else:
                node["review"] = {
                    "queue": "evidence",
                    "reason": "对账发现漂移，需重新抽取确认",
                    "due": today,
                }
            node["version"] = int(node.get("version", 1)) + 1
            node["updated_at"] = now
            node["content_hash"] = node_hash(node)
            touched = True
            changed += 1
        if touched:
            document["nodes"] = [ordered(n, NODE_KEY_ORDER) for n in document["nodes"]]
            path.write_text(
                yaml.safe_dump(
                    document, sort_keys=False, allow_unicode=True, default_flow_style=False, width=200
                ),
                encoding="utf-8",
            )
    return changed
