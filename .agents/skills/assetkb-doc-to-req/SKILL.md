---
name: assetkb-doc-to-req
description: 从需求文档（md/html/word）生成 REQ-* 资产节点。当用户需要把需求文档导入知识库、解析验收条件、生成需求资产时使用。
---

# 从需求文档生成需求资产

## 何时使用

用户有 md/html/word 格式的需求文档，需要导入 AssetKB 知识库生成 REQ-* 节点。

## 步骤

### 1. 确认文档格式

支持的格式：`.md` / `.html` / `.docx`（.docx 需 python-docx）

### 2. 执行导入

```bash
py -3 -m kb build --domain <domain> --docs <文档路径> --write
```

### 3. 验证

```bash
py -3 -m kb check --no-timestamp   # 期望 exit 0
```

## 解析规则（硬编码，不需要 AI 干预）

- **标题切分**：md 按 `##`/`###`，html 按 `<h2>`~`<h6>`，docx 按 Heading 样式
- **验收条件**：列表项 + 含"应当/必须/should/must"的语句
- **标题归一化**：去中文注解，只保留 [A-Za-z0-9_-]，大写（PF-026）
- **缺验收条件**：记 degraded，不静默跳过（PF-013）

## AI 可以增强的部分

- 识别哪些标题段是需求（vs 章节描述）
- 从图片/表格中抽取验收条件（当前只支持文本）
- 建议需求之间的 DERIVED_FROM 关系

## 硬约束

- 不改 E001~E012 / W101~W107 码含义
- 不改退出码语义
- external_ids 用数组 `[{system, key}]`（PF-002）
- 需求是人工权威型，弱证据允许 high（PF-006）
