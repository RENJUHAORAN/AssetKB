# D1 + D2 落地记录

> 决策：**D1 = A（应用 4 个补丁）**、**D2 = A（接入门禁）**
> 执行日期：2026-12-06　目标仓：`F:/AI_Pro_04`
> 分支：`test/locator-contract`（基于 `6e58d4d`），**未合并到 main**

---

## D1：补丁落地

### 执行

```bash
cd F:/AI_Pro_04
git checkout -b test/locator-contract        # 新建分支，不动 main
git apply .../patches/PR-01.patch            # OK
git apply .../patches/PR-02.patch            # OK
git apply .../patches/PR-03.patch            # OK
git apply .../patches/PR-04.patch            # OK
git commit -m "test(locator): add 14 data-testid ..."
```

commit：`038b960`

### 变更

| 文件 | 改动 |
|---|---|
| `BaseModal.vue` | `modal-mask` |
| `ToastHost.vue` | `toast-close` |
| `BooksView.vue` | `books-filters-keyword` / `-category` / `books-row-edit` / `-delete` |
| `MembersView.vue` | `members-filters-keyword` / `-status` / `members-row-detail` / `-edit` / `-delete` |
| `LoansView.vue` | `` `loans-tab-${tab.value}` `` / `loans-row-renew` / `loans-row-return` |

```
5 files changed, 14 insertions(+), 9 deletions(-)
```

### 复测结果（全部实跑）

| 指标 | 应用前 | 应用后 |
|---|---|---|
| `kb probe` 缺口 | 14（P0=10 / P1=4） | **0**（candidates 47 / stable 47） |
| `ui_locator` facts | 2 | **16** |
| 其中 `testid` 类 | 0 | **14**（12 条 high + 2 条组件级 medium） |
| `LOCATES` 边 | 0 | **12** |
| `kb build` 节点/边 | — | 50 节点 / 21 边 |
| `kb check` | — | exit 0，errors 0，warnings 17（W107 孤立资产） |
| 二跑幂等 | — | created 0 / updated 0 |

### 前端自身验证

```
npm run test   → 3 files / 15 tests passed
npm run build  → ✓ built in 1.52s
```

**产物核对**：`dist/assets/*.js` 里能 grep 到全部 **14 个 testid**（含动态模板编译后的形态），说明属性确实进了产物，不是只在源码里。

### 未归属 4 条的原因（不是缺陷）

`BaseModal` / `ToastHost` 是**全局组件**，不属于任何路由页，因此 `page_route=null`、confidence=medium。
`kb` 已把这件事写进 `degraded.notes`（"4 个定位器无法归属页面"），而不是静默丢弃。

---

## D2：门禁接入

### 执行

新增 `F:/AI_Pro_04/.github/workflows/locator-contract.yml`，commit `59c8894`。

| 门禁 | 规则 |
|---|---|
| **门禁 2（核心）** | `kb probe --max-p0 $KB_MAX_P0`，P0 缺口数不增长 |
| 门禁 1 | PR 时比对基线，testid 字面量总数不可回退 |

`KB_MAX_P0` 取仓库变量，默认 `0`（当前基线就是 0）。

### 门禁有效性验证（关键）

| 场景 | 命令 | 结果 |
|---|---|---|
| 修复后 | `kb probe --max-p0 0` | **exit 0**（P0=0） |
| 修复前（`6e58d4d` worktree） | `kb probe --max-p0 0` | **exit 1**，stderr：`[gate] P0 缺口 10 > 上限 0` |

**这条证明门禁真能拦住回退**，不是摆设。

---

## 落地后状态

```
F:/AI_Pro_04
├── main                    6e58d4d（未被改动）
└── test/locator-contract   038b960 (D1) + 59c8894 (D2)   ← 当前检出
    ├── frontend/src/**     14 个 data-testid
    └── .github/workflows/locator-contract.yml
```

工作区干净（`git status` 0 处未提交）。

---

## 待你决定

| # | 事项 | 建议 |
|---|---|---|
| 1 | 是否把 `test/locator-contract` 合入 `main` | 是（测试 + 构建均通过） |
| 2 | 是否到 GitHub 仓库设置变量 `KB_MAX_P0 = 0` | 是（不定则默认 0，行为一致） |
| 3 | 是否继续 D3（先做执行 + 判定） | 是（见 `docs/HANDOVER.md` §5） |

> 注：门禁只在 GitHub Actions 生效。若你实际用的是 GitLab / Jenkins，
> 需要把 `locator-contract.yml` 里的两条命令搬到对应流水线，核心就一行：
> `python -m kb probe --frontend frontend/src --max-p0 $KB_MAX_P0`
