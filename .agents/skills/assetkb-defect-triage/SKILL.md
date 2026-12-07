---
name: assetkb-defect-triage
description: 从 kb run 失败结果归因缺陷，产出 DEF-* 候选。当测试失败需要分析根因、关联缺陷时使用。
---

# 缺陷归因与确认入库

## 何时使用

kb run 执行失败后，需要分析根因并产出缺陷候选。

## 工作流（三步）

### 步骤1：产出候选

```bash
py -3 -m kb triage --run-file <run.json> --out <triage.json>
```

### 步骤2：人工审阅

编辑 triage.json，把要入库的候选 `confirmed` 改为 `true`。

### 步骤3：确认入库

```bash
py -3 -m kb triage --confirm <triage.json> --write
```

## 归因规则（硬编码）

- 从 run 结果提取 fail/error 的 case
- 经 COVERS 边回溯关联的 event/api（根因嫌疑）
- 产出 DEF-* 节点 + FAILED_IN(run) + CAUSED_BY(event/api) 边
- severity：error → P1，fail → P2

## AI 可以增强的部分

- 读 oracle 的 failure message，用自然语言描述根因
- 建议更精确的 CAUSED_BY 目标
- 生成缺陷报告摘要

## 硬约束

- **不自动创建缺陷单**：候选 confirmed 默认 false，人工确认后才入库
- DEF-* 节点走 schema 校验
- error 不计入失败率
