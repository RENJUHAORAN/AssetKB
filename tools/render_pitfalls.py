import sys, yaml
from pathlib import Path
repo = Path(".")
data = yaml.safe_load((repo/"docs/pitfalls.yaml").read_text(encoding="utf-8"))
entries = data["entries"]
def flat(text): return " ".join(str(text).split())

STAGE_TITLES = {"contract": "契约设计", "adapter": "抽取 / 适配器", "modeling": "建模", "process": "组织 / 流程", "ops": "运维 / 工具链"}
STATUS = {"fixed": "已修", "open": "待修", "in_progress": "治理中", "accepted": "接受为已知限制"}
CAT = {"contract_gap": "契约缺失/歧义", "adapter_defect": "适配器实现错", "modeling_gap": "模型表达不了现实",
       "doc_defect": "文档与代码不一致", "convention_gap": "仓库缺少可抽取约定", "env_issue": "环境/工具链问题"}

L = []
L += [f"# 建库踩坑台账（{len(entries)} 条）", "",
      "> 机读副本：`docs/pitfalls.yaml`　结构契约：`docs/pitfalls.schema.json`　自检：`tests/test_pitfalls.py`", "",
      "## 怎么用这份台账", "",
      "1. **接入新仓前**：按 `convention_gap` 那组逐条自查，能省掉一半返工。",
      "2. **改适配器前**：先看 `adapter_defect`，确认要修的是实现而不是契约。",
      "3. **对账出分歧时**：用下面口径表判定\"算不算适配器的错\"，不要临场拍脑袋。",
      "4. **每条都带证据行号**：自检会校验证据可定位；代码改动导致行号失效会让测试红。", "",
      "## 判定口径（度量宪法）", "",
      "| 分类 | 含义 | 是否计入适配器 precision/recall | 替代指标 |", "|---|---|---|---|"]
for cat, meaning, counted, proxy in [
    ("contract_gap", "契约本身缺失/歧义", "⚠️ 只计入契约修正后的复测，不计入当前基线", "contract_corrections"),
    ("adapter_defect", "适配器实现错", "✅ 计入", "—"),
    ("modeling_gap", "模型表达不了现实", "⚠️ 按范围内排除处理", "scope_exclusion"),
    ("doc_defect", "文档与代码不一致", "❌ 不计入", "doc_drift_count"),
    ("convention_gap", "代码/仓库缺少可抽取的约定", "❌ **不计入**，属组织问题", "coverage_ceiling"),
    ("env_issue", "环境/工具链问题", "❌ 不计入", "degraded_sources"),
]:
    L.append(f"| `{cat}` | {meaning} | {counted} | `{proxy}` |")
L += ["",
      "> 示例：`views/*.vue` 无 `data-testid`/`ref`，全是 `class=\"btn\"` → `convention_gap` → **不计入适配器精度**，",
      "> 计入 `coverage_ceiling`（前端定位器上限 = 0）；处置是推动前端补定位契约，不是改适配器。", "",
      "## 索引", "", "| ID | 阶段 | 分类 | 标题 | 状态 | 计入精度 |", "|---|---|---|---|---|---|"]
for e in entries:
    counted = "是" if e["counts_toward_precision"] else f"否（{e.get('proxy_metric')}）"
    L.append(f"| {e['id']} | {STAGE_TITLES[e['stage']]} | {CAT[e['category']]} | {e['title']} | {STATUS[e['status']]} | {counted} |")
L.append("")

for stage, title in STAGE_TITLES.items():
    group = [e for e in entries if e["stage"] == stage]
    if not group: continue
    L += [f"## {title}（{len(group)} 条）", ""]
    for e in group:
        counted = "是" if e["counts_toward_precision"] else f"否 → `{e.get('proxy_metric')}`"
        L += [f"### {e['id']} {e['title']}", "",
              f"- **分类**：`{e['category']}`（{CAT[e['category']]}）　**状态**：{STATUS[e['status']]}　**计入适配器精度**：{counted}",
              f"- **现象**：{flat(e['symptom'])}",
              f"- **根因**：{flat(e['root_cause'])}",
              "- **证据**：" + "、".join(f"`{r}`" for r in e["evidence"]),
              f"- **影响**：{flat(e['impact'])}",
              f"- **解法**：{flat(e['fix'])}",
              f"- **建议**：短期——{flat(e['advice']['short'])}；长期——{flat(e['advice']['long'])}"]
        if e.get("links"):
            L.append("- **关联**：" + "、".join(f"`{x}`" for x in e["links"]))
        L.append("")

L += ["## 维护约定", "",
      "- 新增条目：ID 顺延，`status=open`，必须带 `evidence`（`file:line` 或 `external:<path>:<line>`）。",
      "- 修完：`status` 改 `fixed`，`fix` 写清做法，并补一条回归测试。",
      "- 接受为限制：`status=accepted`，必须给 `proxy_metric`，不允许\"默默放宽\"。",
      "- 修改后跑 `py -3 -m pytest tests/test_pitfalls.py tests/test_evidence_quality.py -q`，MD 与 YAML 必须同时更新。", ""]

(repo/"docs/PITFALLS.md").write_text("\n".join(L), encoding="utf-8")
print("rendered", len(entries), "entries")
