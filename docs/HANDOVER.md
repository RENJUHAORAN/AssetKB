# 交接说明（一页纸）

> **本文是"历史视角"的交接说明；最新状态以 [`STATUS.md`](STATUS.md) 为准。**
> 给接手这件事的人：目标是什么、现在到哪了、怎么跑、还差什么。
> 更新日期：2026-12-06　对应 commit：见 `git log -1`

---

## 1. 最初的目标

**建一套 AI 驱动的测试资产体系，让「需求 → 用例 → 脚本 → 执行 → 判定 → 回馈」整条链路不断点。**

判断标准始终只有两条：
1. AI 产物有没有进 CI 门禁；
2. 执行/失败结果有没有回流到资产库。

不满足这两条，其他都是演示。

---

## 2. 现在到哪了

### 已完成（有测试与实测数据支撑）

| 层 | 产出 | 验证 |
|---|---|---|
| 契约 | `schema/{node,edge,facts,report}.json` + `registry.yaml` | `validate_contract.py` problems=0 |
| CLI | `kb build / check / reconcile / impact / probe / run` | 213 passed |
| 适配器 | OpenAPI、Spring、Vue、HAR | 真仓 50 条对账 |
| 真仓复测 | AI_Pro_04，总体 precision **0.94**（基线 0.89） | `BEFORE-AFTER.md` |
| 前端定位治理 | `locator-gap.csv`（14 缺口）+ `TESTID-GUIDE.md` + 4 个 patch | `patches/README.md` |
| CI 配置 | `kb.yml`（本仓可跑）、`locator-contract.yml`（目标仓模板，默认关闭） | `tests/test_ci_config.py` 8 条 |
| **执行 + 判定** | `kb run`（pytest 载体）+ oracle（assert/contract）+ 四态 + 三段式 | `tests/test_oracle.py` 46、`test_runner.py` 43、`test_contract.py` 16 |
| 运行历史 | `kb run --list/--diff`，追加合并不覆盖，标 unstable | `test_runner.py::test_r5_*` |
| 经验沉淀 | `PITFALLS.md` **32 条**，带 file:line 证据 | `test_pitfalls.py` |

### D1 / D2 已落地（2026-12-06）

| 项 | 结果 | 证据 |
|---|---|---|
| D1 补丁 | 分支 `test/locator-contract`，commit `038b960` | `reports/D1-D2-LANDING.md` |
| D1 效果 | `kb probe` 缺口 **14 → 0**；`LOCATES` 边 0 → 12 | 同上 |
| D1 前端验证 | `npm run test` 15 passed；`npm run build` 成功；产物含 14 个 testid | 同上 |
| D2 门禁 | `.github/workflows/locator-contract.yml`，commit `59c8894` | 同上 |
| D2 有效性 | 修复前 + `--max-p0 0` → **exit 1**（P0=10 超限） | 同上 |

> `main` 未被改动；合并需要你确认。

### 关键结论（真仓实测得来的，不是推测）

- **适配器不是瓶颈**：api recall 0.62→1.00、ui_call 0.00→1.00，都是修代码能解决的
- **state 0.83 不是缺陷**：代码里没有 `getStatus()` 守卫，规则正确地拒绝猜源状态
- **locator 曾为 0.00 不是适配器错**：`views/*.vue` 无 `data-testid`（`convention_gap`）；补 14 个 testid 后缺口归零

---

## 3. 怎么跑（复制即用）

```powershell
# 全量测试
py -3 -m pytest -o addopts="" --tb=no -q

# 契约自检
py -3 tests/validate_contract.py

# 资产门禁（本仓示例）
py -3 -m kb check --no-timestamp

# 前端定位缺口
py -3 -m kb probe --frontend <你的前端源码目录> --out locator-gap.csv

# 变更影响面
py -3 -m kb impact --base origin/main
```

Windows 注意：`python` 可能是 Microsoft Store 占位符，统一用 `py -3`。

---

## 4. 交接基线（2026-12-06 实测，非引用旧数字）

```
$ py -3 -m pytest -o addopts="" --tb=no -q
213 passed in 40.77s

$ py -3 tests/validate_contract.py
nodes=6 edges=5 problems=0
exit=0

$ py -3 -m kb check --no-timestamp
exit=0
status: warn | checked: 11 | errors: 0 | warnings: 4
by_code: {W101: 1, W103: 1, W106: 1, W107: 1}

$ py -3 -m kb probe --frontend F:/AI_Pro_04/frontend
candidates=47  stable=33  gaps=14
P0=10 P1=4 P2=0

$ git -C F:/AI_Pro_04 status --porcelain
（空，0 处改动）
```

`kb check` 的 4 条 warning 是示例仓自身的问题（低置信过期、需求无用例覆盖、缺 snippet_hash、孤立资产），**不是工具缺陷**。

---

## 5. 三个待决事项（需要你拍板，我不替你选）

### D1 · 4 个补丁要不要落地 —— ✅ 已执行（选项 A）

14 个 `data-testid` 现在只存在于 `reports/retest/AI_Pro_04/patches/`，目标仓一行未改。

| | 选项 A：应用 | 选项 B：不应用 |
|---|---|---|
| 动作 | `git apply` 4 个 patch | 保持现状 |
| 收益 | `locator precision` 0.00 → 可测；闭合前端链路 | 无风险，但缺口永远在 |
| 风险 | 极低（沙箱已验证：14 新增 / 0 删除 / 纯属性） | 前端自动化永远做不了 |

**建议 A。** 命令：

```bash
cd F:/AI_Pro_04
git apply --check F:/AI4TESTS/reports/retest/AI_Pro_04/patches/PR-0{1,2,3,4}.patch
git apply         F:/AI4TESTS/reports/retest/AI_Pro_04/patches/PR-0{1,2,3,4}.patch
```

### D2 · 门禁要不要上线 —— ✅ 已执行（选项 A）

模板在 `.github/workflows/locator-contract.yml`，需要仓库变量 `KB_MAX_P0`。

| | 选项 A：上 | 选项 B：不上 |
|---|---|---|
| 动作 | 设 `KB_MAX_P0=10`，PR 时跑 | 无 |
| 收益 | 新代码不再欠债（这是唯一的防腐机制） | — |
| 风险 | 首次可能误伤，需要调阈值 | 老代码继续腐烂 |

**建议 A。** 只开门禁 2（P0 数不增长），先不加 eslint。

### D3 · 链路下一步补哪环

| | 选项 A：先做用例生成 | 选项 B：先做执行 + 判定 |
|---|---|---|
| 收益 | 看起来最"AI" | 真正能出结论 |
| 风险 | 没有 oracle 的用例是空转（见 `PITFALLS` PF-020） | 工作量大 |
| 依赖 | 需要需求文档适配器 | 需要 runner + 断言库 |

**建议 B。** 理由：现在生成了用例也判不了对错，等于造了一堆不产生价值的资产。

---

## 6. 下一步（如果按建议执行）

| 顺序 | 动作 | 预计 |
|---|---|---|
| 1 | 应用 4 个 patch → 重跑 `kb probe` 确认 `gaps=0` → 重测 locator | 0.5 天 |
| 2 | 目标仓接入 `kb check` + `KB_MAX_P0` 门禁 | 0.5 天 |
| 3 | ~~实现「执行 + 判定」最小闭环~~ → **R1~R7 全部完成** | ✅ |

---

## 7. 交给下一个人时，请先读这三份

| 文档 | 为什么先读 |
|---|---|
| `docs/PITFALLS.md` | 34 个已经踩过的坑，能省掉你一半返工 |
| `docs/kb-cli-contract.md` | 命令契约（错误码、退出码、判定口径） |
| `docs/TESTID-GUIDE.md` | 前端定位的规范与门禁，含"什么时候不需要 testid" |

---

## 8. 已知边界（不要期待工具能做这些）

- 适配器是**正则/符号表**，不是编译器级 AST：泛型、注解处理器、反射注册、字符串拼 URL 覆盖不到
- `spec/` 是文件事实源，无数据库/向量索引（规模大了再评估）
- **执行与判定已实现**（`kb run` + oracle：assert / contract），不要再按"没有执行引擎"理解
- 未做的部分：需求系统对接（G1）、缺陷系统对接（G2）、视觉 oracle（G5）——详见 `STATUS.md §3`
- `state` 的源状态只在有 `getStatus()` 守卫时确定，否则记 `*`（**这是设计选择，不是 bug**）
