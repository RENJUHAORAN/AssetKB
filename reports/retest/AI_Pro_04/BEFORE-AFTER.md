# S5 前后对比（终版，同 seed、同判定口径）

> 基线 → 修复（PF-010/011/012-v3/013/014/029/030）→ 复测。
> 判定沿用同一批人工结论；仅 5 条变化项由 AI 判（已在 samples.csv 的 note 中标注）。

## 逐 kind 指标

| kind | 基线 TP/FP/PARTIAL/FN/UNK | 基线 precision / recall | 修复后 TP/FP/PARTIAL/FN/UNK | 修复后 precision / recall |
|---|---|---|---|---|
| api_route | 10/2/0/6/0 | 0.83 / 0.62 | 16/0/0/0/0 | 1.00 / 1.00 |
| ui_route | 4/0/0/0/0 | 1.00 / 1.00 | 4/0/0/0/0 | 1.00 / 1.00 |
| ui_call | 0/0/0/6/0 | n/a / 0.00 | 6/0/0/0/0 | 1.00 / 1.00 |
| dto_field | 10/0/0/0/0 | 1.00 / 1.00 | 12/0/0/0/0 | 1.00 / 1.00 |
| state | 5/0/0/0/1 | 1.00 / 0.83 | 5/0/1/0/0 | 0.83 / 0.83 |
| guard | 4/0/0/0/0 | 1.00 / 1.00 | 4/0/0/0/0 | 1.00 / 1.00 |
| locator | 0/0/2/0/0 | 0.00 / 0.00 | 0/0/2/0/0 | 0.00 / 0.00 |

**总体 precision**：基线 0.89（n=37） → 修复后 **0.94**（95% CI [0.84, 0.98]，n=50）

## 门槛结果

| 门槛 | 基线 | 修复后 | 变化 |
|---|---|---|---|
| api_route recall | 0.62 (未通过) | 1.00 (通过) | ✅ 转通过 |
| ui_route recall | 1.00 (通过) | 1.00 (通过) |  |
| ui_call recall | 0.00 (未通过) | 1.00 (通过) | ✅ 转通过 |
| api_route precision | 0.83 (未通过) | 1.00 (通过) | ✅ 转通过 |
| dto_field precision | 1.00 (通过) | 1.00 (通过) |  |
| state precision | 1.00 (通过) | 0.83 (未通过) | ⚠️ 转未通过（PARTIAL 计入分母） |
| guard precision | 1.00 (通过) | 1.00 (通过) |  |
| ui_call precision | — (待判) | 1.00 (通过) | ✅ 转通过 |

## 仍未通过的两项及根因

| 项 | 现状 | 根因 | 分类 | 处置 |
|---|---|---|---|---|
| state precision 0.83 | STATE-TRANS-01 判 PARTIAL：4 个目标状态正确，源状态全为 `*` | 代码里 `loan.setStatus()` 前没有 `getStatus()==X` 守卫，变量配对后正确地拒绝猜测 | **规则正确、数据不足**——不是 adapter_defect | 保持 `*` 不猜；等代码补守卫，或由人工在 overrides 里补 |
| locator precision 0.00 | 2 条组件级 aria-label，无页面归属 | `views/*.vue` 无 `data-testid`（PF-023） | **convention_gap，不计入适配器精度** | 推动前端补 testid，不改适配器 |
