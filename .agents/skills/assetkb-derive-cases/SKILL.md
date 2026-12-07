---
name: assetkb-derive-cases
description: 从需求（REQ-*）推导测试用例（CASE-*），覆盖等价类/边界值/场景法/状态机/判定表/权限矩阵/异常路径/错误推测等方法论。当用户需要从需求自动生成测试用例时使用。
---

# 从需求推导测试用例

## 何时使用

用户有 REQ-* 需求节点，需要自动推导测试用例。

## 步骤

### 1. 推导用例

```bash
py -3 -m kb derive --from REQ-ORDER-APPROVE --write
```

### 2. 验证

```bash
py -3 -m kb check --no-timestamp   # W103 应消失（需求有了覆盖）
```

## 方法论（图结构驱动，11 种）

| 方法论 | 触发条件 | 生成用例 |
|---|---|---|
| 等价类划分 | REQ 有角色/状态条件 | 有效+无效两类 |
| 边界值分析 | REQ 有数值/范围/长度 | min/max/over/under |
| 场景法 | EV + TRIGGERS 链 | 基本流/备选流/异常流 |
| 状态机测试 | ST + transitions + GUARDS | 有效/无效迁移+守卫 |
| 判定表 | REQ 多条件组合(≥2) | 全组合覆盖 |
| 权限矩阵 | ROLE + AUTHORIZES | 允许+拒绝 |
| 异常路径 | "不允许"/"禁止"条件 | 异常用例 |
| 错误推测 | DEF + REGRESSES | 回归用例 |

## AI 可以增强的部分

- 从自然语言 acceptance_criteria 识别隐含等价类
- 推导场景法的备选流（图里无显式 TRIGGERS 链时）
- 基于历史缺陷模式猜测新错误推测

## 硬约束

- 确定性（P1）：模板驱动，同输入同输出
- 自动连 COVERS + DERIVED_FROM 边
- CASE 节点走 schema 校验
