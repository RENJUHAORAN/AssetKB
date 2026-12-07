---
name: assetkb-onboarding
description: 新仓库接入 AssetKB 的全流程指南。当用户需要把一个新项目接入知识库、跑全量检查、产出健康报告时使用。
---

# 新仓接入全流程

## 何时使用

用户有一个新仓库，需要接入 AssetKB 知识库。

## 步骤

### 1. 抽取资产

```bash
py -3 -m kb build --domain <domain> \
  --backend <后端源码目录> \
  --frontend <前端源码目录> \
  --openapi <契约文件> \
  --docs <需求文档> \
  --write
```

### 2. 门禁检查

```bash
py -3 -m kb check --no-timestamp
```

- exit 0 = 通过
- exit 1 = 有阻断级问题
- exit 4 = 降级（部分数据源不可读）

### 3. 对账

```bash
py -3 -m kb reconcile --no-timestamp
```

检查 ORPHAN（资产在但代码没了）和 UNLINKED（链路缺口）。

### 4. 前端定位缺口

```bash
py -3 -m kb probe --frontend <前端源码目录> --out locator-gap.csv
```

### 5. 变更影响面

```bash
py -3 -m kb impact --base origin/main
```

## 解读结果

- **kb check** 的 JSON 信封含 `summary.by_code`，按错误码优先级修
- **kb reconcile** 的 `items` 里 ORPHAN/UNLINKED 按域分组
- **kb probe** 的 CSV 按 P0/P1/P2 排序，P0 最紧急

## 硬约束

- 先定契约再写采集器
- 不改错误码含义 / 退出码语义
- 适配器只产 facts，不碰 synth/validate/write
- `spec/` 是文件事实源，无 DB
