---
name: assetkb-generate-script
description: 从用例（CASE-*）和接口（API-*）生成可运行的 pytest 脚本。当用户需要自动生成测试脚本、连接 EXECUTES 边时使用。
---

# 从用例生成测试脚本

## 何时使用

用户有 CASE-* 用例节点和关联的 API-* 接口节点，需要生成 pytest 脚本。

## 步骤

### 1. 生成脚本

```bash
py -3 -m kb generate --case <CASE-ID> --write
```

### 2. 验证脚本可执行

```bash
py -3 -m kb run --case <CASE-ID> --contract <openapi.yaml>
```

### 3. 检查结果

- exit 0 = 脚本生成且判定通过
- exit 1 = 脚本执行失败（功能缺陷）
- exit 4 = 环境问题（不是产品 bug）

## 生成规则（硬编码，模板驱动）

- 读 CASE steps/expected/precondition
- 读关联 API（经 COVERS 边反查）的 method/path
- 生成 pytest 文件，含 test_ 函数
- 自动连 EXECUTES 边（SCRIPT -> CASE）
- `generator_version` 写入 SCRIPT-*.props

## AI 可以增强的部分

- 从 CASE expected 生成更精确的 assert 表达式
- 根据 precondition 生成测试数据准备代码
- 生成 mock/stub 代码（当无运行环境时）

## 硬约束

- **可重复生成**：同输入同输出（P1 确定性）
- 生成的脚本必须能被 pytest collect
- 不调 AI/LLM（模板驱动，确定性）
- RUN-* 只写 spec/runs/，绝不改 spec/nodes/
