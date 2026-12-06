"""locator 静态探针的回归测试。"""
from __future__ import annotations

from pathlib import Path

from kb.probe import probe, write_csv


def _write(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


ROUTER = """const routes = [
  { path: '/orders', name: 'orders', component: () => import('@/views/OrdersView.vue') },
  { path: '/orders/:id', name: 'detail', component: () => import('@/views/DetailView.vue') }
]
"""

VIEW = """<template>
  <section>
    <!-- 唯一按钮：role+name 足够，不应报缺口 -->
    <button type="button" @click="create">新增订单</button>

    <!-- 已加 testid：不应报缺口 -->
    <button data-testid="orders-refresh" @click="refresh">刷新</button>

    <!-- v-for 内重复按钮：必须报 P0 -->
    <tr v-for="row in rows" :key="row.id">
      <td><button @click="edit(row)">编辑</button></td>
      <td><button @click="remove(row)">删除</button></td>
    </tr>

    <!-- div 当按钮：必须报 P0 -->
    <div class="btn" @click="open">打开</div>

    <!-- 动态 testid：必须报 P0 -->
    <button :data-testid="'row-' + row.id" @click="pick(row)">选择</button>

    <!-- label[for] 关联的表单控件：不应报缺口 -->
    <label for="q">关键字</label>
    <input id="q" v-model="keyword" />

    <!-- 无名的输入框：必须报 P1 -->
    <input v-model="mystery" />
  </section>
</template>
"""


def test_probe_classifies_gaps(tmp_path):
    root = tmp_path / "web"
    _write(root / "src" / "router" / "index.js", ROUTER)
    _write(root / "src" / "views" / "OrdersView.vue", VIEW)

    result = probe(root)
    summary = result.summary()

    gaps = {(g.page, g.line, g.tag): g for g in result.gaps}
    reasons = " | ".join(g.reason for g in result.gaps)

    assert summary["gaps"] >= 4, summary
    # v-for 重复按钮
    assert any(g.in_vfor and g.urgency == "P0" for g in result.gaps), reasons
    # div 当按钮
    assert any(g.tag == "div" and g.urgency == "P0" for g in result.gaps), reasons
    # 动态 testid
    assert any("动态" in g.reason for g in result.gaps), reasons
    # 无名输入
    assert any(g.tag == "input" and g.urgency == "P1" for g in result.gaps), reasons


def test_probe_skips_stable_elements(tmp_path):
    root = tmp_path / "web"
    _write(root / "src" / "router" / "index.js", ROUTER)
    _write(root / "src" / "views" / "OrdersView.vue", VIEW)

    result = probe(root)
    stable_texts = {c.text for c in result.candidates if c.has_stable}

    # 唯一按钮 + testid 按钮 + label 关联输入，都算已稳定
    assert "新增订单" in stable_texts, stable_texts
    assert any(c.attrs.get("data-testid") == "orders-refresh" for c in result.candidates if c.has_stable)
    # label[for] 关联的输入框：稳定原因是 label，不是 placeholder
    labeled = [c for c in result.candidates if c.has_stable and "label[for]" in c.reason]
    assert labeled, [c.reason for c in result.candidates if c.has_stable]


def test_probe_ignores_layout_divs(tmp_path):
    root = tmp_path / "web"
    _write(
        root / "src" / "views" / "Plain.vue",
        "<template><div class='panel'><p>纯展示</p></div></template>",
    )
    result = probe(root)
    assert result.summary()["candidates"] == 0, [c.tag for c in result.candidates]


def test_probe_suggested_testid_is_ascii_and_unique(tmp_path):
    root = tmp_path / "web"
    _write(root / "src" / "router" / "index.js", ROUTER)
    _write(root / "src" / "views" / "OrdersView.vue", VIEW)

    result = probe(root)
    suggestions = [g.suggested for g in result.gaps]
    assert all(s and s.isascii() for s in suggestions), suggestions
    assert len(suggestions) == len(set(suggestions)), suggestions


def test_probe_csv_has_required_columns(tmp_path):
    root = tmp_path / "web"
    _write(root / "src" / "router" / "index.js", ROUTER)
    _write(root / "src" / "views" / "OrdersView.vue", VIEW)
    result = probe(root)
    out = write_csv(result, tmp_path / "gap.csv")
    header = out.read_text(encoding="utf-8-sig").splitlines()[0]
    for column in ("page", "element", "line", "reason", "urgency", "suggested_testid"):
        assert column in header, header


def test_probe_is_deterministic(tmp_path):
    root = tmp_path / "web"
    _write(root / "src" / "router" / "index.js", ROUTER)
    _write(root / "src" / "views" / "OrdersView.vue", VIEW)
    first = [(g.page, g.line, g.tag, g.suggested) for g in probe(root).gaps]
    second = [(g.page, g.line, g.tag, g.suggested) for g in probe(root).gaps]
    assert first == second


# ---------------------------------------------------------------------------
# 动态 testid 的放行规则（枚举派生允许，索引派生禁止）
# ---------------------------------------------------------------------------
ENUM_VIEW = """<template>
  <section>
    <!-- 枚举派生：允许 -->
    <button v-for="tab in tabs" :key="tab.value" :data-testid="`tabs-${tab.value || 'all'}`">
      {{ tab.label }}
    </button>

    <!-- 索引派生：禁止 -->
    <button v-for="(row, index) in rows" :key="row.id" :data-testid="`row-${index}`">
      {{ row.name }}
    </button>

    <!-- 运行时 id 派生：禁止 -->
    <button v-for="row in rows" :key="row.id" :data-testid="'row-' + row.id">
      {{ row.name }}
    </button>

    <!-- 白名单注释 + 常量枚举：允许 -->
    <!-- kb-probe:allow-enum-testid loanStatus -->
    <button v-for="loanStatus in loanStatuses" :key="loanStatus" :data-testid="`status-${loanStatus}`">{{ loanStatus }}</button>
  </section>
</template>
"""


def test_probe_allows_enum_derived_testid(tmp_path):
    root = tmp_path / "web"
    _write(root / "src" / "views" / "TabsView.vue", ENUM_VIEW)

    result = probe(root)
    stable_reasons = {c.reason for c in result.candidates if c.has_stable}
    gap_reasons = {c.reason for c in result.gaps}

    # 枚举派生 + 白名单：稳定
    assert any("枚举派生" in reason for reason in stable_reasons), stable_reasons
    assert any("白名单" in reason for reason in stable_reasons), stable_reasons

    # 索引派生 / 运行时 id：仍是 P0 缺口
    dynamic_gaps = [g for g in result.gaps if "动态表达式" in g.reason]
    assert len(dynamic_gaps) == 2, [(g.suggested, g.reason) for g in result.gaps]


def test_probe_rejects_index_derived(tmp_path):
    root = tmp_path / "web"
    _write(
        root / "src" / "views" / "Idx.vue",
        '<template><button v-for="(r, i) in rows" :data-testid="`row-${i}`">x</button></template>',
    )
    result = probe(root)
    assert result.gaps, "索引派生必须报缺口"
    assert any("动态表达式" in g.reason for g in result.gaps), [g.reason for g in result.gaps]


def test_probe_whitelist_requires_name_match(tmp_path):
    """白名单注释点名的变量必须真的出现在 testid 里，否则不放行。"""
    root = tmp_path / "web"
    _write(
        root / "src" / "views" / "Bad.vue",
        "<!-- kb-probe:allow-enum-testid somethingElse -->\n"
        '<template><button v-for="(r, i) in rows" :data-testid="`row-${i}`">x</button></template>',
    )
    result = probe(root)
    assert any("动态表达式" in g.reason for g in result.gaps), [g.reason for g in result.gaps]
