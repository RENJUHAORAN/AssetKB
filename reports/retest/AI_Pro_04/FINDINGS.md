# AI_Pro_04 基线勘查结论（S1 产出）

> 仓：`F:/AI_Pro_04`（BookNest，Spring Boot 2.7 / Java 8 + Vue 3 / Vite），**只读**，commit 见 `baseline.json`。
> 这些缺陷已台账化：`docs/PITFALLS.md` 中的 PF-010 ~ PF-016。
> 基线 = **未修改任何适配器**的情况下跑出来的结果，用于 50 条人工对账。

## 基线数字

| 项 | 值 |
|---|---|
| facts | 34（spring 28 / vue 6） |
| nodes | 36（api 16 / event 9 / page 4 / state 5 / locator 2） |
| edges | 9（全部是 `IMPLEMENTS`） |
| build 退出码 | **4（degraded）** |
| 金标准接口 | 16（`docs/API.md`） |
| 金标准路由 | 4（`router/index.js`） |
| 金标准前端调用 | 16（`src/api/*.js`） |
| 抽到的前端调用 | **0** |

## 六个缺陷（都有 file:line 证据）

| # | 严重度 | 现象 | 根因（代码位置） | 对指标的影响 |
|---|---|---|---|---|
| **D0** | P0 | 6 条接口路径是中文注释，如 `GET /api/books/分页查询图书，支持关键字/分类过滤` | `_route_args()` 对无参注解仍用 `text.find("(")` 向后扫，撞上下一行 `@Operation(summary=...)` 的括号（`BookController.java:31-32`） | api precision/recall 同时掉：6 条 FP + 6 条 FN |
| **D1** | P0 | `ui_call` = 0，`CALLS` 边 = 0 | 调用扫描被写在 `if path.suffix != ".vue": continue` 之后（`kb/adapters/vue.py`），`src/api/*.js` 从未被扫描 | ui_call recall = 0 |
| **D2** | P0 | 状态迁移 = 0 | 规则只认 `if (getStatus()==X) { setStatus(Y) }`；实际代码是裸 `loan.setStatus(LoanStatus.BORROWED)`（`LoanService.java:92/115`） | state recall 掉一半，`GUARDS` 边 0 条 |
| **D3** | P1 | 2 条 locator 找不到所属页面，`LOCATES` = 0，且 `degraded` 里无任何提示 | 组件级 testid/aria（`BaseModal.vue`、`ToastHost.vue`）没有 route 上下文时被静默丢弃 | 覆盖率看起来"有产出"，实际不可用 |
| **D4** | P0 | `node_modules/decimal.js` 读取失败（Permission denied），且扫描范围包含 `node_modules`/`dist` | `rglob("*.js")` 未排除目录，且匹配到**名为 `*.js` 的目录** | 崩溃式 degraded + 结果污染风险 |
| **D5** | P2 | `ErrorCode` 被当成 `state` 节点 | 枚举识别不区分"状态机枚举"与"错误码枚举" | state precision 受影响（需人工判定是否 FP） |

次生污染：D0 的中文路径进了 ID（如 `API-LIBRARY-GET-API-LOANS-STATUS-BORROWED-RETURNED-OVERDUE`），说明**错误路径会一路污染到节点标识**，不只是展示层。

## 已确认"不是缺陷"的观察

- **前端无 `data-testid`/`ref`**：`views/*.vue` 全是 `class="btn ..."`。这是**定位契约缺失**，属组织问题，不是适配器 bug；对账时按"契约缺失"记，不计入适配器精度。
- **`docs/API.md` 与代码一致**：16 条端点逐条对得上（差异只在文档标题带中文注解，已修正解析）。

## 对账样本（`samples.csv`）

- 共 **50** 条：api 18（16 金标准 + 2 条契约外预测）、路由 4、DTO 10、state 6、guard 4、ui_call 6、locator 2。
- **12 条已自动判定**（仅限定义上可确定的两类，已标注 `auto:`）：`<MISSING>` → `FN`，`<NOT-IN-CONTRACT>` → `FP`。
- **38 条待人工判定**，见 `samples.csv` 的 `verdict` 列。
- 另有 **4 条**契约外预测因配额未入样（`samples.meta.json: extra_api_not_sampled`），不影响精度结论（均为 D0 同类）。

## S5 修复计划（按此清单）

1. **D0**：`_route_args` 只接受注解名后同一行的 `(`；无参注解返回空路径。
2. **D4**：适配器统一排除 `node_modules`/`dist`/`target`/`.git`，并跳过非文件。
3. **D1**：调用扫描覆盖 `.js/.ts`，并建「api 模块 → import 它的 view」映射回填 `page_route`。
4. **D2**：迁移规则 v2 —— 裸 `setStatus(Y)` + 同方法内 `getStatus()==X` → 迁移；无守卫则 `medium`。
5. **D3**：0 条或无法归属时写 `degraded`，不静默。
6. **D5**：不擅自改判定口径，交人工/规则评审后在报告中列为"已知分类问题"。

预期效果（复测目标）：api recall 16/16、ui_call recall ≥ 6/6、state 至少出现 2 条迁移、`LOCATES`/`CALLS` 边出现。
