# 可 git apply 的补丁清单

> 目标仓：`F:\AI_Pro_04`　基线 commit：`6e58d4d`
> 生成方式：读仓内当前内容 → 内存编辑 → `git diff --no-index` 计算 → 修正为 `a/` `b/` 前缀
> **生成过程未修改目标仓**（只读取）。

- **PR-01** 组件层：遮罩点击关闭 + toast 关闭按钮 — `PR-01.patch`（2 文件 / 2 处）
- **PR-02** /books 图书管理：筛选控件 + 行内操作 — `PR-02.patch`（1 文件 / 4 处）
- **PR-03** /members 会员管理：筛选控件 + 行内操作 — `PR-03.patch`（1 文件 / 5 处）
- **PR-04** /loans 借阅管理：状态 tab + 续借/还书 — `PR-04.patch`（1 文件 / 3 处）

## 应用方式

```bash
cd F:/AI_Pro_04
git apply --check F:/AI4TESTS/reports/retest/AI_Pro_04/patches/PR-01.patch
git apply --check F:/AI4TESTS/reports/retest/AI_Pro_04/patches/PR-02.patch
# …… 逐个 check 通过后再 apply
```

## 建议顺序

| 顺序 | 补丁 | 应用后 `KB_MAX_P0` |
|---|---|---|
| 1 | PR-01 | 8 |
| 2 | PR-02 | 6 |
| 3 | PR-03 | 3 |
| 4 | PR-04 | 0 |
