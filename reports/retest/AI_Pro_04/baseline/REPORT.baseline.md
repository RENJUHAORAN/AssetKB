# AI_Pro_04 复测报告

- 样本总数：50　已判：50　UNKNOWN：1（2%，不进 precision/recall 分母）
- precision = TP / (TP + FP + PARTIAL)；PARTIAL 不算 TP
- recall 分母（gold scope）：api_route=16，dto_field=10，guard=4，locator=2，state=6，ui_call=6，ui_route=4

| kind | TP | FP | PARTIAL | FN | UNKNOWN | precision | recall | precision 95% CI |
|---|---|---|---|---|---|---|---|---|
| api_route | 10 | 2 | 0 | 6 | 0 | 0.83 | 0.62 | [0.55, 0.95] |
| dto_field | 10 | 0 | 0 | 0 | 0 | 1.00 | 1.00 | [0.72, 1.00] |
| guard | 4 | 0 | 0 | 0 | 0 | 1.00 | 1.00 | [0.51, 1.00] |
| locator | 0 | 0 | 2 | 0 | 0 | 0.00 | 0.00 | [0.00, 0.66] |
| state | 5 | 0 | 0 | 0 | 1 | 1.00 | 0.83 | [0.57, 1.00] |
| ui_call | 0 | 0 | 0 | 6 | 0 | n/a | 0.00 | [0.00, 0.00] |
| ui_route | 4 | 0 | 0 | 0 | 0 | 1.00 | 1.00 | [0.51, 1.00] |

**总体 precision**: 0.89  （95% CI [0.75, 0.96]，n=37）

## 结论

> 更新：DTO 10 条经确认改判为 `TP`（evidence 行号已修正、类型 10/10 与源码一致）。UNKNOWN 率 22% → 2%。

| # | 门槛 | 结果 | 根因（对应台账） |
|---|---|---|---|
| 1 | api_route recall = 1.0 | ❌ **0.62（10/16）** | PF-010：无参 `@GetMapping` 吞掉下一行 `@Operation` 的括号 |
| 2 | api_route precision ≥ 0.90 | ❌ **0.83** | 同 PF-010，另产生 2 条中文路径 FP |
| 3 | ui_route recall = 1.0 | ✅ 1.00（4/4） | — |
| 4 | ui_call recall ≥ 0.75 | ❌ **0.00（0/6）** | PF-011：调用扫描被关在 `.vue` 分支内 |
| 5 | state precision ≥ 0.90 | ✅ 1.00 | — |
| 6 | state recall（迁移探针） | ⚠️ 5/6，迁移 0 条 | PF-012：只认 guarded 写法，真实是裸 `setStatus` |
| 7 | guard precision ≥ 0.90 | ✅ 1.00（4/4） | — |
| 8 | dto_field precision ≥ 0.90 | ✅ **1.00（10/10）** | 改判后达标 |
| 9 | locator | ⚠️ 0 TP / 2 PARTIAL | PF-023：前端无 `data-testid`（**convention_gap，不计入适配器精度**） |

**基线总体 precision 0.89（95% CI [0.75, 0.96]，n=37）**。

## 待修清单（S5 输入）

| 优先级 | 缺陷 | 预期收益 |
|---|---|---|
| P0 | PF-010 无参注解解析 | api recall 0.62 → 1.00，precision 0.83 → 1.00 |
| P0 | PF-011 `.js` 不扫描调用 | ui_call recall 0 → 1.00 |
| P0 | PF-012 裸 `setStatus` 不进迁移 | state recall + 迁移边 |
| P1 | PF-014 扫 `node_modules`/`dist` | 消除崩溃式 degraded |
| P1 | PF-013 定位器无归属不报 degraded | 让缺失可见 |

修完用同 seed 复测，预期 api / ui_call / state 三项门槛转通过。

## 门槛判定

| 门槛 | 目标 | 实际 | 结论 |
|---|---|---|---|
| api_route recall | 1.00 | 0.62 | 未通过 |
| ui_route recall | 1.00 | 1.00 | 通过 |
| ui_call recall | 0.75 | 0.00 | 未通过 |
| api_route precision | 0.90 | 0.83 | 未通过 |
| dto_field precision | 0.90 | 1.00 | 通过 |
| state precision | 0.90 | 1.00 | 通过 |
| guard precision | 0.90 | 1.00 | 通过 |
| ui_call precision | 0.90 | — | 待判 |
