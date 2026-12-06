# 补标 PR 清单（按页面拆分）

> 来源：`kb probe --frontend frontend/src` → `locator-gap.csv`
> 基线：候选 47，已可用 role/label 定位 33，**真缺口 14**（P0 10 / P1 4）
> 目标仓：`F:/AI_Pro_04`（**本文档只是提案，未改动任何源码**）

## 拆分原则

1. **一个 PR 一个页面**，最多 ≤ 6 个元素 —— 便于 review、便于回滚
2. **优先 P0**（v-for 重复元素），P1 可与业务需求同批
3. 每个 testid **必须**在 PR 描述里附一条目标用法（证明它会被用）
4. **不删不改已有定位方式**（class/文案保持原样，只新增属性）

---

## PR 批次总览

| 批次 | 页面 | 文件 | 元素数 | P0 | P1 | 风险 |
|---|---|---|---|---|---|---|
| **PR-1** | 组件层 | `BaseModal.vue`、`ToastHost.vue` | 2 | 2 | 0 | 低（组件复用广，但只是加属性） |
| **PR-2** | /books | `BooksView.vue` | 4 | 2 | 2 | 低 |
| **PR-3** | /members | `MembersView.vue` | 5 | 3 | 2 | 低 |
| **PR-4** | /loans | `LoansView.vue` | 3 | 3 | 0 | 中（tab 用 v-for，需按 value 派生） |

**合计 14 项**，建议 4 个 PR 分批合并，每批之间隔 1~2 天，避免与业务分支冲突。

### 已决策：P0/P1 统一走 A（仅加 testid）

| 级别 | 修复方式 | 数量 | 说明 |
|---|---|---|---|
| P0 | 加 `data-testid` | 10 | v-for 重复元素 / div 冒充按钮 |
| P1 | 加 `data-testid` | 4 | 表单控件，**不改 DOM 结构**，不补 `label[for]` |
| — | 合计 | **14** | 全部落地后 `KB_MAX_P0` 可设 0 |

> P1 选 A 的权衡见文末附录。好处是 PR 风格统一、回归面最小；
> 代价是这 4 个控件仍只能用 `getByTestId`，拿不到 `getByLabel`。

---

## PR-1：组件层（2 项，建议最先做）

### 1.1 `frontend/src/components/BaseModal.vue:3` — 遮罩点击关闭

```diff
-    <div class="modal-mask" @click.self="emit('close')">
+    <div class="modal-mask" data-testid="modal-mask" @click.self="emit('close')">
```

- **理由**：`<div>` 充当可交互元素，无 role，只能靠 class 定位
- **目标用法**：`await page.getByTestId('modal-mask').click({ position: { x: 5, y: 5 } })` 验证"点击遮罩关闭"
- **注意**：不要改成 `role="button"` —— 遮罩不是按钮，会污染无障碍树

### 1.2 `frontend/src/components/ToastHost.vue:7` — toast 关闭按钮

```diff
-        <button type="button" class="toast-close" aria-label="关闭提示" @click="toast.remove(item.id)">
+        <button type="button" class="toast-close" aria-label="关闭提示" data-testid="toast-close" @click="toast.remove(item.id)">
```

- **理由**：在 `v-for` 内，多条 toast 会同时存在，`getByRole` 会命中多个
- **目标用法**：`page.getByTestId('toast-close').first().click()` 或配合 toast 文本定位
- **注意**：多个 toast 时建议再加 `:data-toast-id="item.id"` 做精确选择

---

## PR-2：/books 图书管理（4 项）

### 2.1 `BooksView.vue:6-12` — 关键字搜索框（P1）

```diff
           <input
             v-model="filters.keyword"
+            data-testid="books-filters-keyword"
             class="input"
             type="search"
```

- **理由**：无 `label[for]`、无 `aria-label`，`placeholder` 会随文案变
- **目标用法**：`page.getByTestId('books-filters-keyword').fill('Randal')`

### 2.2 `BooksView.vue:13` — 分类筛选（P1）

```diff
-          <select v-model="filters.category" class="input" @change="applyFilters">
+          <select v-model="filters.category" class="input" data-testid="books-filters-category" @change="applyFilters">
```

- **目标用法**：`page.getByTestId('books-filters-category').selectOption('TECHNOLOGY')`

### 2.3 `BooksView.vue:54` — 行内"编辑"按钮（P0）

```diff
-                <button type="button" class="btn btn-sm btn-ghost" @click="openEdit(book)">编辑</button>
+                <button type="button" class="btn btn-sm btn-ghost" data-testid="books-row-edit" @click="openEdit(book)">编辑</button>
```

- **理由**：在 `v-for` 内，每行一个
- **目标用法**：`page.getByRole('row', { name: /三体/ }).getByTestId('books-row-edit').click()`
- **建议**：同时给 `<tr>` 加 `:data-book-id="book.id"`，用 `page.locator('[data-book-id="3"]')` 限定行

### 2.4 `BooksView.vue:55` — 行内"删除"按钮（P0）

```diff
-                <button type="button" class="btn btn-sm btn-danger-ghost" @click="removeBook(book)">删除</button>
+                <button type="button" class="btn btn-sm btn-danger-ghost" data-testid="books-row-delete" @click="removeBook(book)">删除</button>
```

> **命名修正**：探针建议的是 `books-edit` / `books-delete`，此处改为 `books-row-edit` / `books-row-delete`，
> 因为按 `{page}-{block}-{element}` 规范，`row` 是必须的 block 段（否则将来 toolbar 上的编辑按钮无处安放）。

---

## PR-3：/members 会员管理（5 项）

### 3.1 `MembersView.vue:6-12` — 关键字搜索框（P1）
```diff
           <input
             v-model="filters.keyword"
+            data-testid="members-filters-keyword"
```

### 3.2 `MembersView.vue:13` — 状态筛选（P1）
```diff
-          <select v-model="filters.status" class="input" @change="applyFilters">
+          <select v-model="filters.status" class="input" data-testid="members-filters-status" @change="applyFilters">
```

### 3.3 `MembersView.vue:51` 行内详情（P0）
### 3.4 `MembersView.vue:52` 行内编辑（P0）
### 3.5 `MembersView.vue:53` 行内删除（P0）

```diff
-                <button type="button" class="btn btn-sm btn-ghost" @click="openDetail(member)">详情</button>
-                <button type="button" class="btn btn-sm btn-ghost" @click="openEdit(member)">编辑</button>
-                <button type="button" class="btn btn-sm btn-danger-ghost" @click="removeMember(member)">删除</button>
+                <button type="button" class="btn btn-sm btn-ghost" data-testid="members-row-detail" @click="openDetail(member)">详情</button>
+                <button type="button" class="btn btn-sm btn-ghost" data-testid="members-row-edit" @click="openEdit(member)">编辑</button>
+                <button type="button" class="btn btn-sm btn-danger-ghost" data-testid="members-row-delete" @click="removeMember(member)">删除</button>
```

- **目标用法**：
  -  + 断言弹窗标题
  -  + 断言表单已填充
  -  + 断言确认弹窗出现
- **建议**：`<tr>` 加 `:data-member-id="member.id"`

---

## PR-4：/loans 借阅管理（3 项，风险中等）

### 4.1 `LoansView.vue:7-16` — 状态 tab（P0，需按值派生）

```diff
             <button
               v-for="tab in tabs"
               :key="tab.value"
               type="button"
               class="tab"
+              :data-testid="`loans-tab-${tab.value || 'all'}`"
               :class="{ 'tab-active': filters.status === tab.value }"
               @click="switchTab(tab.value)"
             >
```

- **为什么用动态 testid 而不违反"禁动态"规则**：这里的动态是**枚举值派生**（tabs 是常量数组），
  不是序号派生。规范允许"由**业务枚举**派生"，禁止"由**索引**派生"。
- **目标用法**：`page.getByTestId('loans-tab-BORROWED').click()`
- **替代方案**：如果团队坚持纯字面量，就给每个 tab 单独判断：`:data-testid="tab.value === '' ? 'loans-tab-all' : 'loans-tab-' + tab.value"`

### 4.2 `LoansView.vue:56-65` — 行内"续借"（P0）

```diff
                 <button
                   v-if="loan.status !== 'RETURNED'"
                   type="button"
                   class="btn btn-sm btn-ghost"
+                  data-testid="loans-row-renew"
                   :disabled="!loan.renewable"
                   :title="loan.renewable ? '续借 7 天（每笔仅一次）' : '已续借或已逾期，不可续借'"
                   @click="renew(loan)"
```

- **目标用法**：`row.getByTestId('loans-row-renew').click()`；另可用 `toBeDisabled()` 验证"已逾期不可续借"

### 4.3 `LoansView.vue:66-73` — 行内"还书"（P0）

```diff
                 <button
                   v-if="loan.status !== 'RETURNED'"
                   type="button"
                   class="btn btn-sm btn-primary"
+                  data-testid="loans-row-return"
                   @click="giveBack(loan)"
```

- **目标用法**：`row.getByTestId('loans-row-return').click()`，随后断言行内出现"已还"

---

## 与探针建议的差异（需评审确认）

| 探针建议 | 本文档建议 | 原因 |
|---|---|---|
| `books-edit` | `books-row-edit` | 补 `row` block 段，避免将来 toolbar 编辑按钮重名 |
| `loans-tab-label` | `loans-tab-${value}` | 探针从 `{{ tab.label }}` 取的名字不稳定（文案会变），应用枚举值 |
| `toasthost-close` | `toast-close` | 组件名不必进 testid，语义优先 |
| `basemodal-div` | `modal-mask` | 同义；且避免暴露实现细节（`div`） |

---

## 每个 PR 的验收清单

```markdown
- [ ] 只新增属性，未删除任何现有 class / 文案 / 事件
- [ ] 每个 testid 在 PR 描述里附了一条目标 Playwright 用法
- [ ] `kb probe --frontend frontend/src --max-p0 <当前值>` 通过（P0 数不增）
- [ ] `npm run test` 通过
- [ ] 手测一次目标交互（点击/输入）表现不变
```

## 合并后的门禁值刷新

| 合并到 | `KB_MAX_P0` 应设为 |
|---|---|
| PR-1 后 | 8 |
| PR-2 后 | 6 |
| PR-3 后 | 3 |
| PR-4 后 | **0** |

> 设成 0 之后，任何新增缺口都会让 CI 红 —— 这才是"无断点"的开始。

---

## 附：P1 修复路径（已决策：方案 A）

P1 是"表单控件无 `label[for]`"。两条路径对比过：

| 路径 | 改动 | 收益 | 结论 |
|---|---|---|---|
| **A. 加 testid** | 每个控件 +1 属性 | 快；改动面最小，与其他 testid 命名一致 | ✅ **采用** |
| B. 补 `label[for]`/`id` | 每个控件 +2 属性，需重构包裹结构 | 同时改善无障碍 | 暂不采用 |

**决策（2026-12-06）**：P1 统一走 A —— 直接加 `data-testid`，**不动现有 DOM 结构**。

理由：
1. 老项目动 `<span>` → `<label for>` 会连带影响 `form-grid` 布局与校验提示位置，回归面大于收益
2. 与 P0 的修复方式一致，PR 内风格统一，review 成本最低
3. 无障碍改进可作为**独立技术债**单独立项，不与测试契约改造混在一个 PR

> 注意：A 路径**不产生** `getByLabel` 能力，这 4 个控件仍只能用 `getByTestId` 定位。
> 若将来补了 `label[for]`，testid 可保留（不冲突），无需回退。
