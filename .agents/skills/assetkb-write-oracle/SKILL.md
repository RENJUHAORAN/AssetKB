---
name: assetkb-write-oracle
description: 从用例（CASE-*）的 expected 结果生成 assert 断言表达式。当用户需要自动生成 oracle 断言、降低 oracle 编写门槛时使用。
---

# 从用例编写 Oracle 断言

## 何时使用

用户有 CASE-* 用例节点，需要生成 assert oracle 断言表达式。

## 步骤

### 1. 生成 oracle

```bash
py -3 -m kb write-oracle --case CASE-ORDER-APPROVE-MAIN --write
```

### 2. 验证

生成的表达式会自动过 AST 白名单编译校验。编译失败的不入库。

## 规则映射（硬编码）

| 自然语言 | 生成的 assert |
|---|---|
| "状态 = APPROVED" | `$.state == 'APPROVED'` |
| "HTTP 200" | `$.status == 200` |
| "错误码 INVALID" | `$.code == 'INVALID'` |
| "列表非空" | `len($.items) > 0` |

## AI 可以增强的部分

- 生成更复杂的表达式（如"列表按时间倒序" → `$.items[0].created_at >= $.items[1].created_at`）
- 从 precondition 生成前置断言

## 硬约束

- AST 白名单编译校验（E012 阻断，绝不兜底 pass）
- 禁止 eval/import/dunder/属性访问
- 自动连 ASSERTS 边（ORAC → CASE）
