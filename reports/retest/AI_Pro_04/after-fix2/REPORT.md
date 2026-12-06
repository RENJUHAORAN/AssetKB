# AI_Pro_04 复测报告

- 样本总数：50　已判：50　UNKNOWN：0（0%，不进 precision/recall 分母）
- precision = TP / (TP + FP + PARTIAL)；PARTIAL 不算 TP
- recall 分母（gold scope）：api_route=16，dto_field=12，guard=4，locator=2，state=6，ui_call=6，ui_route=4

| kind | TP | FP | PARTIAL | FN | UNKNOWN | precision | recall | precision 95% CI |
|---|---|---|---|---|---|---|---|---|
| api_route | 16 | 0 | 0 | 0 | 0 | 1.00 | 1.00 | [0.81, 1.00] |
| dto_field | 12 | 0 | 0 | 0 | 0 | 1.00 | 1.00 | [0.76, 1.00] |
| guard | 4 | 0 | 0 | 0 | 0 | 1.00 | 1.00 | [0.51, 1.00] |
| locator | 0 | 0 | 2 | 0 | 0 | 0.00 | 0.00 | [0.00, 0.66] |
| state | 5 | 0 | 1 | 0 | 0 | 0.83 | 0.83 | [0.44, 0.97] |
| ui_call | 6 | 0 | 0 | 0 | 0 | 1.00 | 1.00 | [0.61, 1.00] |
| ui_route | 4 | 0 | 0 | 0 | 0 | 1.00 | 1.00 | [0.51, 1.00] |

**总体 precision**: 0.94  （95% CI [0.84, 0.98]，n=50）

## 门槛判定

| 门槛 | 目标 | 实际 | 结论 |
|---|---|---|---|
| api_route recall | 1.00 | 1.00 | 通过 |
| ui_route recall | 1.00 | 1.00 | 通过 |
| ui_call recall | 0.75 | 1.00 | 通过 |
| api_route precision | 0.90 | 1.00 | 通过 |
| dto_field precision | 0.90 | 1.00 | 通过 |
| state precision | 0.90 | 0.83 | 未通过 |
| guard precision | 0.90 | 1.00 | 通过 |
| ui_call precision | 0.90 | 1.00 | 通过 |
