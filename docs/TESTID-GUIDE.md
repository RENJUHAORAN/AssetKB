# 定位契约（data-testid）指南

> 适用：Vue / React 前端仓。目标不是"给所有元素加 testid"，而是**保证关键交互与关键状态可被稳定定位**。
> 配套工具：`kb probe --frontend <src>` → 产出 `locator-gap.csv`（缺口清单 + 建议 testid）。

---

## 0. 先别加 testid：查询优先级

按 Testing Library / Playwright 的官方优先级，**大部分元素不需要 testid**：

| 优先级 | 方式 | 示例 | 什么时候可靠 |
|---|---|---|---|
| 1 | Role + 可访问名 | `getByRole('button', { name: '提交' })` | 原生 `<button>`/`<a>`/`<input>` 且有唯一文案 |
| 2 | 关联 label | `getByLabel('书名')` | `<label for>` 或 `<label>` 包裹 |
| 3 | Placeholder | `getByPlaceholder('请输入')` | 占位文案稳定（一般不建议，见下） |
| 4 | 可见文本 | `getByText('保存成功')` | 断言结果时可用 |
| 5 | **testid** | `getByTestId('books-form-isbn')` | 前四种都不成立时 |

**结论**：只有当元素**重复出现**（v-for 内）或**无稳定文案**（图标按钮、动态文案）时才必须加 testid。

> **补充（表单控件）**：表单控件若没有 `label[for]` 或 `aria-label`，有两种修法：
> **A 直接加 testid**（改动最小，推荐用于老项目）；**B 补 `label[for]`+`id`**（同时改善无障碍）。
> 少数团队选 A 是可以的，但要接受"这 4 个控件拿不到 `getByLabel`"，并把补 label 单列为技术债。

---

## 1. 命名规范

```
{page}-{block}-{element}[-{qualifier}]
```

| 段 | 规则 | 示例 |
|---|---|---|
| `page` | 路由名（去斜杠），组件级用组件名 | `books`、`members`、`basemodal` |
| `block` | 语义区块（可选）：`filters`、`form`、`row`、`toolbar` | `books-form` |
| `element` | 元素语义名 | `isbn`、`submit`、`edit`、`status-badge` |
| `qualifier` | 仅动态列表项使用，**由业务 id 派生** | `row-42` |

### 三条铁律

| 铁律 | 反例 | 为什么 |
|---|---|---|
| **永不复用**：删了就删了 | 旧的 `books-submit-btn` 给了新按钮 | 老用例会静默测错对象 |
| **不含 UI 细节** | `books-red-btn`、`books-big-card` | 改样式就废 |
| **不含序号**（动态项除外） | `books-input-2`、`books-input-3` | 改布局顺序就废 |

### 允许的例外

- **v-for 列表项**：`data-testid="books-row"`，配合 `:data-id="row.id"` 做行定位
- **动态状态**：把状态编码进名字，如 `loan-status-returned`（用于断言展示态）

---

## 2. 老项目落地节奏

**不要一次性补 200 个 testid**，会 PR 冲突到没人 review。

| 阶段 | 动作 | 产出 |
|---|---|---|
| W1 | `kb probe --frontend ./src` 出全量清单 | `locator-gap.csv`，P0/P1/P2 分级 |
| W2 | **只上 CI 门禁 2**（P0 数量冻结，不许增长） | 新代码不再欠债 |
| W3–W6 | 跟着业务需求、按改动热点页面分批补 P0（每批 ≤ 30 个） | 缺口逐步收敛 |
| W7 | 清单收敛后上 eslint 规则 + 门禁 1 | 长期防腐 |
| 持续 | 每周跑探针，diff 增量贴 PR | 防止腐烂 |

---

## 3. 紧急度定义（探针输出的 `urgency` 列）

| 级别 | 判据 | 典型场景 |
|---|---|---|
| **P0** | 仅 testid 能定位 | v-for 内重复按钮、`div` 充当按钮、动态拼接的 testid |
| **P1** | 有弱信号但不可靠 | 表单控件无 `label[for]`/`aria-label`；同页多个同名元素 |
| **P2** | 已有稳定方式 | 唯一按钮可用 `getByRole`，**不需要 testid** |

---

## 4. ESLint 规则（可直接用）

```bash
npm i -D eslint-plugin-testing-library
```

```json
{
  "overrides": [
    {
      "files": ["**/*.vue"],
      "rules": {
        "no-restricted-syntax": [
          "error",
          {
            "selector": "VAttribute[directive=true][key.name.name='bind'][key.argument.name='data-testid']:not([value.expression.type='TemplateLiteral'])",
            "message": "只允许「枚举派生」的模板字符串 testid（如 `loans-tab-${tab.value}`）。索引/序号派生一律禁止，改用具名静态 testid + :data-id。"
          }
        ]
      }
    },
    {
      "files": ["**/*.ts", "**/*.tsx", "**/*.js", "**/*.jsx"],
      "rules": {
        "no-restricted-syntax": [
          "error",
          {
            "selector": "JSXAttribute[name.name='data-testid'][value.expression.type!='Literal'][value.expression.type!='TemplateLiteral']",
            "message": "data-testid 只能是字面量或枚举派生模板字符串。"
          }
        ]
      }
    }
  ]
}
```

### 例外条款：什么算「枚举派生」

| 允许 ✅ | 禁止 ❌ |
|---|---|
| `` :data-testid="`loans-tab-${tab.value}`" `` （值是**业务枚举**） | `` :data-testid="`row-${index}`" `` （**索引**派生） |
| `` :data-testid="`loan-${loan.status}`" `` （状态码） | `` :data-testid="`btn-${Math.random()}`" `` （**随机值**） |
| `` :data-testid="tab.value === '' ? 'loans-tab-all' : 'loans-tab-' + tab.value" `` （显式枚举分支） | `` :data-testid="'row-' + item.id" `` （**运行时 id**） |

**判据只有一条**：

> 模板里插值的变量，其取值集合必须是**代码里写死的常量数组/枚举**（如 `const tabs = [{value:'BORROWED'}, ...]`），
> 而不是来自运行时数据（`index`、`row.id`、`Date.now()`、随机数）。

为什么：

- **枚举派生** → 测试能枚举出所有可能的选择器，可以写 `getByTestId('loans-tab-BORROWED')`
- **运行时派生** → 测试无法预知值，等于没有 testid，且无法做缺口统计

### 对应的运行时校验（补 ESLint 的盲区）

ESLint 只能看语法形态，看不出插值变量是否真是枚举。所以再加一条**探针校验**：

```python
# kb/probe.py 已内置：动态 testid 一律记为 P0 缺口
candidate.reason = "data-testid 为动态表达式，测试不可静态定位"
```

若某条动态 testid 属于"枚举派生"，在代码里加一行白名单注释，探针会跳过：

```vue
<!-- kb-probe:allow-enum-testid tabs 是常量枚举数组 -->
<button
  v-for="tab in tabs"
  :data-testid="`loans-tab-${tab.value || 'all'}`"
>
```

推荐做法：**白名单只允许用于常量数组**，且必须在注释里点名变量名（`tabs`），便于 review 时核对。

### 探针的两级判定（已实现）

| 判定 | 触发条件 | 结果 |
|---|---|---|
| 静态字面量 | `data-testid="books-row-edit"` | ✅ 稳定 |
| **枚举派生（自动识别）** | 模板字符串，插值主变量命中 `value/status/type/kind/level/category/code` | ✅ 稳定，reason 记为「枚举派生」 |
| **枚举派生（白名单）** | 上方 5 行内有 `kb-probe:allow-enum-testid <变量名>`，且变量名出现在 testid 里 | ✅ 稳定，reason 记为「已白名单」 |
| 索引 / 运行时 id 派生 | 插值主变量命中 `index/i/idx/key/id`，或含 `'a' + x` 拼接 | ❌ **P0 缺口** |

> 从严原则：单个标识符（如 `status-${s}`）**不会**被自动识别为枚举派生——
> 语法上无法证明 `s` 来自常量数组，必须显式加白名单注释。避免"放松后泛滥"。

补充两条项目内约定（可写进 `docs/CONVENTIONS.md` 或 code review checklist）：

1. **禁止**用 `class` / 层级 CSS 选择器写测试：`page.locator('.btn.btn-primary')` ❌
2. 新增交互元素时**必须**同步给出定位方式（role 名或 testid），缺的代码评审不通过。

---

## 5. CI 门禁（GitHub Actions）

```yaml
name: locator-contract

on: [pull_request]

jobs:
  gate:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with: { python-version: "3.12" }
      - run: pip install pyyaml jsonschema

      # 门禁 1：testid 字面量总数不可回退
      - name: testid 数量不回退
        run: |
          before=$(git show ${{ github.event.pull_request.base.sha }}:frontend/src 2>/dev/null | grep -ro 'data-testid="[^"]*"' | sort -u | wc -l)
          after=$(grep -ro 'data-testid="[^"]*"' frontend/src | sort -u | wc -l)
          echo "before=$before after=$after"
          if [ "$after" -lt "$before" ]; then
            echo "::error::testid 从 $before 降到 $after"
            exit 1
          fi

      # 门禁 2：P0 缺口数不增长（核心）
      - name: P0 缺口不增长
        run: |
          python -m kb probe --frontend frontend/src --out gap.csv --max-p0 ${{ vars.KB_MAX_P0 || 10 }}
```

**门禁 2 是灵魂**：老代码可以慢慢还债，新代码不能欠。上线时把当时的 P0 数写进仓库变量 `KB_MAX_P0`，之后只准降不准升。

### GitLab CI

```yaml
locator-gate:
  stage: test
  image: python:3.12-slim
  script:
    - pip install pyyaml jsonschema
    - python -m kb probe --frontend frontend/src --out gap.csv --max-p0 $KB_MAX_P0
  artifacts:
    when: always
    paths: [gap.csv]
```

---

## 6. 三个真实风险与缓解

| 风险 | 表现 | 缓解 |
|---|---|---|
| **补了没人用** | testid 加了但没写过用例，半年后被人删掉 | 每个 testid 必须对应 ≥1 条用例；门禁 1 只统计"有用例覆盖"的 testid |
| **动态 testid 造假** | 用 `:data-testid="'btn-' + idx"` 蒙混门禁 | ESLint 规则直接禁；门禁只统计**字面量** |
| **清单腐烂** | 扫一次就没人看 | 探针进 CI（每周），增量 diff 贴 PR 评论 |

---

## 7. 用探针自检（本仓示例）

```bash
py -3 -m kb probe --frontend frontend/src --out reports/locator-gap.csv
```

输出示例（AI_Pro_04 真实结果：47 个候选，33 个已可用 role/label 定位，**只剩 14 个缺口**）：

| urgency | page | element | 建议 testid | 原因 |
|---|---|---|---|---|
| P0 | /loans | button | `loans-renew` | v-for 内重复元素 |
| P0 | /members | button | `members-delete` | v-for 内重复元素 |
| P1 | /books | input | `books-filters-keyword` | 无 label[for]/aria-label |

> 注意：探针会先剔除"能用 `getByRole`/`getByLabel` 定位"的元素。
> 所以**清单里的每一条都是"不改代码就没法自动化的"**，这才是真正的债务。
