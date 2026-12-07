# 建库踩坑台账（34 条）

> 机读副本：`docs/pitfalls.yaml`　结构契约：`docs/pitfalls.schema.json`　自检：`tests/test_pitfalls.py`

## 怎么用这份台账

1. **接入新仓前**：按 `convention_gap` 那组逐条自查，能省掉一半返工。
2. **改适配器前**：先看 `adapter_defect`，确认要修的是实现而不是契约。
3. **对账出分歧时**：用下面口径表判定"算不算适配器的错"，不要临场拍脑袋。
4. **每条都带证据行号**：自检会校验证据可定位；代码改动导致行号失效会让测试红。

## 判定口径（度量宪法）

| 分类 | 含义 | 是否计入适配器 precision/recall | 替代指标 |
|---|---|---|---|
| `contract_gap` | 契约本身缺失/歧义 | ⚠️ 只计入契约修正后的复测，不计入当前基线 | `contract_corrections` |
| `adapter_defect` | 适配器实现错 | ✅ 计入 | `—` |
| `modeling_gap` | 模型表达不了现实 | ⚠️ 按范围内排除处理 | `scope_exclusion` |
| `doc_defect` | 文档与代码不一致 | ❌ 不计入 | `doc_drift_count` |
| `convention_gap` | 代码/仓库缺少可抽取的约定 | ❌ **不计入**，属组织问题 | `coverage_ceiling` |
| `env_issue` | 环境/工具链问题 | ❌ 不计入 | `degraded_sources` |

> 示例：`views/*.vue` 无 `data-testid`/`ref`，全是 `class="btn"` → `convention_gap` → **不计入适配器精度**，
> 计入 `coverage_ceiling`（前端定位器上限 = 0）；处置是推动前端补定位契约，不是改适配器。

## 索引

| ID | 阶段 | 分类 | 标题 | 状态 | 计入精度 |
|---|---|---|---|---|---|
| PF-001 | 契约设计 | 契约缺失/歧义 | YAML 隐式时间戳导致 schema 假失败 | 已修 | 否（contract_corrections） |
| PF-002 | 契约设计 | 契约缺失/歧义 | external_ids 用字典写法导致唯一性校验失效 | 已修 | 否（contract_corrections） |
| PF-003 | 契约设计 | 契约缺失/歧义 | ID 规范允许 -NN 但正则没实现 | 已修 | 否（contract_corrections） |
| PF-004 | 契约设计 | 契约缺失/歧义 | 边主键唯一导致多条断言互相覆盖 | 接受为已知限制 | 否（contract_corrections） |
| PF-005 | 契约设计 | 契约缺失/歧义 | report schema 缺少 AFFECTED 码 | 已修 | 否（contract_corrections） |
| PF-006 | 契约设计 | 契约缺失/歧义 | E002 把人工确认的用例判成证据不足 | 已修 | 否（contract_corrections） |
| PF-007 | 契约设计 | 契约缺失/歧义 | 空域注册时 E010 误杀全部节点 | 已修 | 否（contract_corrections） |
| PF-008 | 契约设计 | 契约缺失/歧义 | reconcile 改写 STALE 的 hash 会掩盖漂移 | 已修 | 否（contract_corrections） |
| PF-009 | 契约设计 | 契约缺失/歧义 | 对账阈值默认阻断把体检变成门禁 | 已修 | 否（contract_corrections） |
| PF-010 | 抽取 / 适配器 | 适配器实现错 | 无参 @GetMapping 向后扫到下一个注解 | 已修 | 是 |
| PF-011 | 抽取 / 适配器 | 适配器实现错 | 前端调用扫描被关在 .vue 分支内 | 已修 | 是 |
| PF-012 | 抽取 / 适配器 | 适配器实现错 | 状态迁移只认带守卫的写法 | 已修 | 是 |
| PF-013 | 抽取 / 适配器 | 适配器实现错 | 定位器找不到页面时被静默丢弃 | 已修 | 是 |
| PF-014 | 抽取 / 适配器 | 环境/工具链问题 | 扫描 node_modules/dist 并命中同名目录 | 已修 | 否（degraded_sources） |
| PF-015 | 抽取 / 适配器 | 模型表达不了现实 | 错误码枚举被建模成状态机 | 接受为已知限制 | 否（manual_adjudication） |
| PF-016 | 抽取 / 适配器 | 适配器实现错 | 注释文本经错误路径污染节点 ID | 已修 | 是 |
| PF-017 | 抽取 / 适配器 | 适配器实现错 | 迁移证据只挂在枚举文件上 | 已修 | 是 |
| PF-018 | 抽取 / 适配器 | 适配器实现错 | 合成器忽略 subject_hint 导致 UNNAMED | 已修 | 是 |
| PF-019 | 抽取 / 适配器 | 适配器实现错 | snippet_hash 用相对路径计算导致全量 W106 | 已修 | 是 |
| PF-020 | 建模 | 模型表达不了现实 | 没有 oracle 的用例等于空转 | 已修 | 否（scope_exclusion） |
| PF-021 | 建模 | 模型表达不了现实 | 数据管道仓里事件语义不成立 | 接受为已知限制 | 否（scope_exclusion） |
| PF-022 | 建模 | 模型表达不了现实 | 跨域引用缺少归属边导致 E010 | 接受为已知限制 | 否（scope_exclusion） |
| PF-023 | 组织 / 流程 | 仓库缺少可抽取约定 | 前端无 testid，定位契约整体缺失 | 治理中 | 否（coverage_ceiling） |
| PF-024 | 组织 / 流程 | 仓库缺少可抽取约定 | 前端调用集中封装，页面归属需 import 图 | 已修 | 否（coverage_ceiling） |
| PF-025 | 运维 / 工具链 | 仓库缺少可抽取约定 | 无静态 OpenAPI，契约获取依赖运行时 | 接受为已知限制 | 否（coverage_ceiling） |
| PF-026 | 组织 / 流程 | 文档与代码不一致 | 文档标题带中文注解，金标准解析需归一化 | 已修 | 否（doc_drift_count） |
| PF-027 | 组织 / 流程 | 文档与代码不一致 | 金标准与适配器同源会低估误差 | 已修 | 否（measurement_bias） |
| PF-028 | 组织 / 流程 | 文档与代码不一致 | 抽样表 evidence 行号偏移，人工对账会被带偏 | 已修 | 否（measurement_bias） |
| PF-029 | 抽取 / 适配器 | 适配器实现错 | 测试代码被当成生产代码建模 | 已修 | 是 |
| PF-030 | 抽取 / 适配器 | 适配器实现错 | 源状态未知的迁移被当成守卫，产出假 guard | 已修 | 是 |
| PF-031 | 组织 / 流程 | 仓库缺少可抽取约定 | 探针若只认 testid，会把 role/label 误报成缺口 | 已修 | 否（coverage_ceiling） |
| PF-032 | 组织 / 流程 | 仓库缺少可抽取约定 | 一刀切禁动态 testid 会误伤枚举派生写法 | 已修 | 否（coverage_ceiling） |
| PF-033 | 抽取 / 适配器 | 适配器实现错 | runner 整文件重写把运行历史抹掉 | 已修 | 否（degraded_sources） |
| PF-034 | 抽取 / 适配器 | 适配器实现错 | 子进程输出硬解 UTF-8 导致 runner 崩溃 | 已修 | 否（degraded_sources） |

## 契约设计（9 条）

### PF-001 YAML 隐式时间戳导致 schema 假失败

- **分类**：`contract_gap`（契约缺失/歧义）　**状态**：已修　**计入适配器精度**：否 → `contract_corrections`
- **现象**：`valid_from: 2026-03-01` 不加引号时，node schema 报 "'datetime.date' is not of type 'string'"， 但字段内容看起来完全正确。
- **根因**：PyYAML 会把未加引号的 ISO 日期解析为 date 对象；JSON Schema 的 type/format 校验因此失败。 这是加载层的问题，不是数据的问题。
- **证据**：`docs/kb-cli-contract.md:21`、`schema/node.schema.json:53`
- **影响**：出现"数据正确但校验不过"的假失败，开发者会去改 schema 而不是改写法。
- **解法**：契约加入 P7（spec 必须是 JSON 兼容子集）；loader 用 yaml.compose 检测 timestamp tag 并报 E001，带行号。
- **建议**：短期——spec 里的日期/时间一律加引号。；长期——把"YAML 子集检查"做成 pre-commit 快路径，避免问题进 CI。
- **关联**：`kb-cli-contract#P7`、`E001`

### PF-002 external_ids 用字典写法导致唯一性校验失效

- **分类**：`contract_gap`（契约缺失/歧义）　**状态**：已修　**计入适配器精度**：否 → `contract_corrections`
- **现象**：`jira: ORDER-1024` 的写法在 YAML 里是嵌套键，E011 的冲突检测匹配不到， 同一外部 ID 可以挂到两个节点上。
- **根因**：YAML 把 `key: value` 解析为映射，外部系统名与 ID 被拆成两层； schema 的 propertyNames 无法表达"复合键"。
- **证据**：`schema/node.schema.json:81`、`schema/registry.yaml:199`
- **影响**：外部系统与资产的映射失真，缺陷/需求回流会挂错节点。
- **解法**：改为数组 `[{system, key}]`，用 (system,key) 复合键做唯一性校验与 E011 判定。
- **建议**：短期——复合键一律用数组/对象，不要用"带冒号的键名"。；长期——外部 ID 映射需要与 Jira/禅道做双向对账，纳入 reconcile。
- **关联**：`E011`

### PF-003 ID 规范允许 -NN 但正则没实现

- **分类**：`contract_gap`（契约缺失/歧义）　**状态**：已修　**计入适配器精度**：否 → `contract_corrections`
- **现象**：定位器 ID `LOC-ORDER-ORDERLIST-A11Y-1` 被判 E003，而 id_rules 文档明确允许 `[-NN]` 后缀。
- **根因**：文档写的是 `<SEMANTIC>[-NN]`，正则却是 `(-[A-Z][A-Z0-9]*)+`——每段必须以字母开头， 纯数字段不合法。描述性语法与可执行语法脱节。
- **证据**：`schema/registry.yaml:192`、`schema/node.schema.json:28`
- **影响**：合法的同名多实例资产无法入库，只能靠无意义前缀区分。
- **解法**：正则改为 `^[A-Z]{2,10}(-[A-Z][A-Z0-9]*)+(-[0-9]{1,3})?$`，node/edge/registry 三处同步。
- **建议**：短期——契约里出现"描述性语法"时，必须同时给出可执行正则。；长期——schema 与 registry 的正则应由同一常量生成，避免再次漂移。
- **关联**：`E003`

### PF-004 边主键唯一导致多条断言互相覆盖

- **分类**：`contract_gap`（契约缺失/歧义）　**状态**：接受为已知限制　**计入适配器精度**：否 → `contract_corrections`
- **现象**：同一事件上有两条不同状态迁移时，`GUARDS` 边只剩一条，`assert` 被后者覆盖。
- **根因**：边主键定义为 `from|predicate|to`，无法表达"同一对端点、多条断言"。
- **证据**：`kb/model.py:18`、`schema/edge.schema.json:1`
- **影响**：状态守卫信息部分丢失，且丢失是静默的。
- **解法**：接受为已知限制：多条断言应拆成多条 oracle 资产，而不是堆在 assert 上（契约已写明）。
- **建议**：短期——一个 assert 只表达一个条件；多条件拆 oracle。；长期——若真实需求普遍，需给边加 ordinal，或把"守卫迁移"升为独立节点类型。
- **关联**：`PF-020`

### PF-005 report schema 缺少 AFFECTED 码

- **分类**：`contract_gap`（契约缺失/歧义）　**状态**：已修　**计入适配器精度**：否 → `contract_corrections`
- **现象**：`kb impact` 的输出过不了自己的 report.schema.json。
- **根因**：items[].code 的 pattern 只列了 E/W 码与 reconcile 分类，漏了 impact 的 AFFECTED。
- **证据**：`schema/report.schema.json:81`
- **影响**：消费者校验失败，等于 impact 报告不可用。
- **解法**：pattern 增加 `AFFECTED`；契约文档 §7 已有示例。
- **建议**：短期——新增命令前先确认输出码在 pattern 白名单内。；长期——让 CI 对所有命令的输出做 schema 校验（golden 测试）。
- **关联**：`AFFECTED`

### PF-006 E002 把人工确认的用例判成证据不足

- **分类**：`contract_gap`（契约缺失/歧义）　**状态**：已修　**计入适配器精度**：否 → `contract_corrections`
- **现象**：用例与 oracle 由人工评审确认、证据是 manual，却因"弱证据不得 high"报 E002。
- **根因**：规则没有区分"系统型资产（必须有强证据）"与"人工权威型资产（人工确认即权威）"。
- **证据**：`kb/validate.py:27`、`kb/validate.py:99`
- **影响**：合法的用例资产无法入库，团队会直接 ignore 规则。
- **解法**：增加 strong_required_types 白名单，E002 只对 api/event/page/locator 等生效。
- **建议**：短期——证据规则要按资产类型分档，不要一刀切。；长期——每类资产给出"权威来源"定义，写进 registry 而不是代码。
- **关联**：`E002`

### PF-007 空域注册时 E010 误杀全部节点

- **分类**：`contract_gap`（契约缺失/歧义）　**状态**：已修　**计入适配器精度**：否 → `contract_corrections`
- **现象**：仓库没有 DOM-* 节点时，所有节点都被报跨域违规。
- **根因**：把"未配置域注册表"当成"域非法"，缺少"未配置即跳过"的语义。
- **证据**：`kb/validate.py:306`
- **影响**：新仓库首次接入直接红，劝退使用者。
- **解法**：仅当存在 DOM-* 节点时才启用域校验，否则跳过并记 degraded 说明。
- **建议**：短期——校验规则要区分"不满足"与"未配置"。；长期——给每条规则定义 enabled_when 前置条件。
- **关联**：`E010`

### PF-008 reconcile 改写 STALE 的 hash 会掩盖漂移

- **分类**：`contract_gap`（契约缺失/歧义）　**状态**：已修　**计入适配器精度**：否 → `contract_corrections`
- **现象**：一旦对账自动更新 content_hash，漂移检测（E006）就再也报不出来。
- **根因**：把"让报告变绿"当成目标，而不是"让问题可见"。
- **证据**：`kb/reconcile.py:25`
- **影响**：知识库会静默腐烂，并失去唯一的漂移信号。
- **解法**：reconcile 只标 deprecated / 补 review，绝不改写 STALE 的 hash；内容更新只能走 kb build。
- **建议**：短期——对账只做标记，不做内容修复。；长期——把"自动修复"与"检测"拆成两条命令，各自留审计记录。
- **关联**：`E006`

### PF-009 对账阈值默认阻断把体检变成门禁

- **分类**：`contract_gap`（契约缺失/歧义）　**状态**：已修　**计入适配器精度**：否 → `contract_corrections`
- **现象**：每周 reconcile 因 orphan>0 让流水线变红，团队开始绕过。
- **根因**：fail_on_threshold 默认 true，与"对账是体检"的定位冲突。
- **证据**：`.kb/policy.yaml:48`
- **影响**：告警疲劳，最终所有人忽略结果。
- **解法**：默认 false，只在显式 --fail-on 或 policy 打开时阻断。
- **建议**：短期——体检类命令默认不阻断。；长期——区分 gate（阻断）与 report（告警）两类命令，策略文件分别配置。
- **关联**：`ORPHAN`

## 抽取 / 适配器（14 条）

### PF-010 无参 @GetMapping 向后扫到下一个注解

- **分类**：`adapter_defect`（适配器实现错）　**状态**：已修　**计入适配器精度**：是
- **现象**：6 条接口路径变成中文注释，如 `GET /api/books/分页查询图书，支持关键字/分类过滤`。
- **根因**：`_route_args` 对无参注解仍向后查找 `(`，撞上下一行 `@Operation(summary=...)` 的括号， 把 summary 字符串当成了路径。
- **证据**：`kb/adapters/spring.py:50`、`external:F:/AI_Pro_04/backend/src/main/java/com/example/library/controller/BookController.java:31`
- **影响**：真仓基线 16 条接口里 6 条错误、6 条漏抽（precision 与 recall 同时下降）。
- **解法**：只接受与注解名之间仅含空白（至多 1 换行）的括号；无参注解视为空路径，由类级 prefix 决定。实测：真实仓 api 召回 10/16 -> 16/16，契约外错误 6 -> 0。
- **建议**：短期——解析注解先判定"有没有参数"，再解析参数。；长期——适配器加"注解参数边界"单测：无参/单行/多行三种形态各一条。
- **关联**：`D0`、`API-X01`、`API-X02`

### PF-011 前端调用扫描被关在 .vue 分支内

- **分类**：`adapter_defect`（适配器实现错）　**状态**：已修　**计入适配器精度**：是
- **现象**：`ui_call` 恒为 0、`CALLS` 边为 0，即使 `src/api/*.js` 里明确有 `http.get('/loans')`。
- **根因**：调用与定位器的提取写在 `if path.suffix != ".vue": continue` 之后，.js/.ts 从未进入该分支。
- **证据**：`kb/adapters/vue.py:114`
- **影响**：整个前端调用维度不可用（真仓 16 条调用全丢）。
- **解法**：调用与定位器提取拆开：.vue 走模板，.js/.ts/.vue 全部走调用提取；用 import 图把 api 模块回填到引用它的页面。实测：真实仓前端调用 0/16 -> 16/16。
- **建议**：短期——文件类型过滤要写在"只属于该类型"的逻辑内，不要包住整段循环。；长期——适配器用"按扩展名分派"的显式路由，避免一个 continue 带走半边功能。
- **关联**：`D1`

### PF-012 状态迁移只认带守卫的写法

- **分类**：`adapter_defect`（适配器实现错）　**状态**：已修　**计入适配器精度**：是
- **现象**：真实仓状态迁移抽出 0 条，但代码里明确有 `loan.setStatus(LoanStatus.BORROWED)`。
- **根因**：规则只匹配 `if (getStatus()==X) { setStatus(Y) }`，而真实代码多为裸 setStatus （状态由业务方法语义决定）。
- **证据**：`kb/adapters/spring.py:38`、`external:F:/AI_Pro_04/backend/src/main/java/com/example/library/service/LoanService.java:92`
- **影响**：state recall 归零，`GUARDS` 边缺失，改 Service 的影响面为 0。
- **解法**：迁移规则 v3：同一方法内 getStatus()==X 守卫，且必须与 setStatus(Y) 作用于**同一变量**才算 (X,Y) high；裸 setStatus -> (*,Y) medium；源状态为 * 的迁移不再产出 guard（PF-030）。实测：真实仓迁移 0 -> 4 条，假 guard 25 -> 0。
- **建议**：短期——抽取规则要按"真实代码风格"取样，而不是按教科书写法。；长期——每引入一条规则，先在 ≥3 个真实仓上统计命中率，再决定是否默认开启。
- **关联**：`D2`

### PF-013 定位器找不到页面时被静默丢弃

- **分类**：`adapter_defect`（适配器实现错）　**状态**：已修　**计入适配器精度**：是
- **现象**：2 条组件级 aria-label 生成了 locator 节点，但 `LOCATES` 边为 0，degraded 里没有任何提示。
- **根因**：无 route 上下文时只把 confidence 降为 low，没有把"无法归属"作为可观测事实上报。
- **证据**：`kb/adapters/vue.py:177`
- **影响**：看板显示"有定位器产出"，实际不可执行，属于假绿。
- **解法**：无法归属页面的定位器不再静默：写入 degraded（含组件名与条数）。实测：2 条 locator 全部可见。
- **建议**：短期——降级要显式，不要用低置信度当静音开关。；长期——把 degraded 纳入验收指标（degraded_count 必须可解释）。
- **关联**：`D3`

### PF-014 扫描 node_modules/dist 并命中同名目录

- **分类**：`env_issue`（环境/工具链问题）　**状态**：已修　**计入适配器精度**：否 → `degraded_sources`
- **现象**：`node_modules/decimal.js` 读取报 Permission denied——因为 decimal.js 是一个目录； 同时 dist 里的构建产物会被当源码扫描。
- **根因**：`rglob("*.js")` 未排除依赖/产物目录，且 glob 会匹配目录名。
- **证据**：`kb/adapters/vue.py:76`
- **影响**：崩溃式降级 + 结果污染（同一调用出现多份）。
- **解法**：统一 iter_sources()：排除 node_modules/dist/build/target/.git/.venv 等目录，且只接受真实文件（跳过名为 xxx.js 的目录）。实测：崩溃式 degraded 1 -> 0。
- **建议**：短期——任何 rglob 都要配一份 ignore 列表。；长期——把忽略规则放进适配器元数据，审计时能看到"排除了什么"。
- **关联**：`D4`

### PF-015 错误码枚举被建模成状态机

- **分类**：`modeling_gap`（模型表达不了现实）　**状态**：接受为已知限制　**计入适配器精度**：否 → `manual_adjudication`
- **现象**：`ErrorCode` 生成 ST- 节点，与 LoanStatus 同级。
- **根因**：枚举识别只看 `enum` 关键字，不区分"状态机枚举"与"常量枚举"（错误码/分类/等级）。
- **证据**：`kb/adapters/spring.py:25`、`external:F:/AI_Pro_04/backend/src/main/java/com/example/library/common/ErrorCode.java:11`
- **影响**：state 精度受影响，图里出现无意义的"状态"。
- **解法**：接受为已知限制：靠人工判定，不为单个仓加特例规则。
- **建议**：短期——状态机枚举应满足"被 setStatus/getStatus 使用"或命名含 Status/State。；长期——若要自动收敛，需引入"枚举用途"推断（赋值点 + 字段类型），并接受一定误判。
- **关联**：`D5`

### PF-016 注释文本经错误路径污染节点 ID

- **分类**：`adapter_defect`（适配器实现错）　**状态**：已修　**计入适配器精度**：是
- **现象**：节点 ID 出现 `API-LIBRARY-GET-API-LOANS-STATUS-BORROWED-RETURNED-OVERDUE`。
- **根因**：路径错误（PF-010）后，sanitize 只做字符替换，未做路径合法性校验， 错误语义一路进入标识。
- **证据**：`kb/synth.py:43`、`reports/retest/AI_Pro_04/FINDINGS.md:30`
- **影响**：错误会固化进 ID，后续修正会产生新 ID 与大量 churn。
- **解法**：已修：synth.py 加 `_is_valid_api_path` 值域校验（path 必须 `/` 开头、不含空格与非 ASCII），不合法直接拒收并记 skipped。`test_synth.py` 加 `test_pf016_invalid_api_path_rejected` + `test_pf016_valid_path_still_works`。
- **建议**：短期——合成前先做"值域校验"，别让脏值进入 ID。；长期——ID 生成应是"纯函数 + 前置断言"，断言失败必须可见。
- **关联**：`D0`、`D6`

### PF-017 迁移证据只挂在枚举文件上

- **分类**：`adapter_defect`（适配器实现错）　**状态**：已修　**计入适配器精度**：是
- **现象**：修好迁移抽取后，改 Service 的 impact 仍为 0，只有改枚举文件才命中。
- **根因**：迁移事实只有一条 evidence（枚举声明行），没有把发现迁移的那一行（Service 里）作为证据。
- **证据**：`kb/adapters/spring.py:475`
- **影响**：影响面分析对最常见的改动位置失效。
- **解法**：已修：把迁移所在方法行作为额外 evidence 合并进 state_enum 事实，并按调用图回连事件。
- **建议**：短期——证据要记在"最可能被改的那一行"。；长期——每条资产定义"漂移敏感行"，纳入 E006 覆盖。
- **关联**：`GUARDS`

### PF-018 合成器忽略 subject_hint 导致 UNNAMED

- **分类**：`adapter_defect`（适配器实现错）　**状态**：已修　**计入适配器精度**：是
- **现象**：出现 `LOC-ORDER-UNNAMED`，并因节点缺失报 E004 悬空边。
- **根因**：`_fact_node_id` 用 props 推导 seed，忽略了适配器显式给出的 `subject_hint.id_seed`。
- **证据**：`kb/synth.py:376`
- **影响**：资产 ID 与事实脱节，边指向不存在的节点。
- **解法**：已修：优先使用 subject_hint.id_seed，props 推导仅作兜底。
- **建议**：短期——合成器以适配器的显式声明为准，推导只是兜底。；长期——给合成器加"seed 来源"日志，便于排查同名冲突。
- **关联**：`E004`

### PF-019 snippet_hash 用相对路径计算导致全量 W106

- **分类**：`adapter_defect`（适配器实现错）　**状态**：已修　**计入适配器精度**：是
- **现象**：所有代码证据都报 W106（缺 snippet_hash），漂移不可验证。
- **根因**：`code_evidence` 把展示用相对路径同时用于读文件，cwd 不同就读不到，hash 静默为 None。
- **证据**：`kb/adapters/base.py:53`
- **影响**：E006 全程失效，等于没有漂移检测。
- **解法**：已修：展示路径与读取路径分离（abs_path 参数）。
- **建议**：短期——"展示路径"与"IO 路径"永远分开。；长期——证据结构里显式区分 display_path / resolved_path。
- **关联**：`E006`、`W106`

### PF-029 测试代码被当成生产代码建模

- **分类**：`adapter_defect`（适配器实现错）　**状态**：已修　**计入适配器精度**：是
- **现象**：LoanServiceTest 里的 setStatus 被算进状态迁移与 guard，产出 5 条只在测试里成立的资产； 排除测试目录时又因用绝对路径判断，把项目根下的 tests/ 误判成测试目录，整仓解析为空。
- **根因**：枚举 .java 时未区分 src/main 与 src/test；排除逻辑用 path.parts（绝对路径）判断， 只要仓库本身在某个 tests/ 目录下就会全军覆没。
- **证据**：`kb/adapters/spring.py:242`、`tests/test_s5_fixes.py:280`
- **影响**：资产里混入测试行为，影响面分析与回归范围都会失真。
- **解法**：只取相对 root 的路径段判断；排除 src/test、*Test.java/*IT.java/*Spec.java 与 target 等目录， 并写入 degraded 说明排除了几个文件。
- **建议**：短期——路径过滤一律用相对路径，绝不用绝对路径切段。；长期——把"生产/测试"分区作为适配器元数据声明，审计时能看到排除了什么。
- **关联**：`D2`、`PF-012`

### PF-030 源状态未知的迁移被当成守卫，产出假 guard

- **分类**：`adapter_defect`（适配器实现错）　**状态**：已修　**计入适配器精度**：是
- **现象**：修复迁移召回后 guard 从 0 暴增到 25 条，表达式全是 `state == *`， 4 条 guard 对账全部判 FP，把 guard precision 从 1.00 拉到 0.00。
- **根因**：迁移规则允许源状态为 *（方法内无 getStatus() 守卫），但下游"每条迁移都产 guard"的假设没改， 于是没有前置条件的迁移也生成了守卫资产。
- **证据**：`kb/adapters/spring.py:170`、`reports/retest/AI_Pro_04/BEFORE-AFTER.md:1`
- **影响**：一个"提高召回"的修复，直接让另一个维度的精度归零。
- **解法**：源状态为 * 的迁移只登记迁移、不产 guard，并写 degraded 说明原因； 实测 guard 25 -> 0（AUTH/DUP/R3/R8 回到与基线一致的 `<none>`）。
- **建议**：短期——没有前置条件的迁移不能当守卫。；长期——任何"提高召回"的规则上线前，必须同时检查它是否会制造新的 FP 类别。
- **关联**：`PF-012`、`GUARD`

### PF-033 runner 整文件重写把运行历史抹掉

- **分类**：`adapter_defect`（适配器实现错）　**状态**：已修　**计入适配器精度**：否 → `degraded_sources`
- **现象**：连续跑两次 kb run，spec/runs/order.yaml 里只剩最后一条 RUN 记录，第一条凭空消失； kb run --diff 永远只有 1 条数据可比。
- **根因**：write_runs 每次 write_text 覆盖整个文件，没有按 id 合并； 而 RUN 记录天然是"多次追加"的语义。
- **证据**：`kb/runner.py:446`、`tests/test_runner.py:788`
- **影响**：运行历史不存在 -> 无法对比、无法识别 unstable、无法追溯回归。
- **解法**：write_runs 改为按 id 追加合并（同 run_id 覆盖，幂等），边按 (from,predicate,to) 去重合并； 实测两次运行后历史为 2 条，同 id 重跑仍为 1 条。
- **建议**：短期——「记录型」数据一律追加合并，不要整文件重写。；长期——写入路径要么是幂等 upsert，要么是纯追加；覆盖式写入只适用于「生成物」。
- **关联**：`R5`

### PF-034 子进程输出硬解 UTF-8 导致 runner 崩溃

- **分类**：`adapter_defect`（适配器实现错）　**状态**：已修　**计入适配器精度**：否 → `degraded_sources`
- **现象**：Windows 上 pytest 输出含 GBK 混排时，kb run 在 subprocess 读线程里抛 UnicodeDecodeError，整个运行失败，且堆栈指向 threading 让人误以为是并发问题。
- **根因**：subprocess.run(..., text=True, encoding="utf-8") 会强制按 UTF-8 解码； Windows 控制台默认 GBK，pytest 的中文输出会混入 GBK 字节。
- **证据**：`kb/runner.py:225`、`tests/test_runner.py:1`
- **影响**：本地必崩、CI（Linux）不崩 —— 最难排查的一类"只在我机器上坏"。
- **解法**：改为二进制捕获 + 容错解码（utf-8 -> gbk -> latin-1 三级回退）， 再把解码后的文本写日志与解析。
- **建议**：短期——跨平台子进程输出不要硬编码编码。；长期——统一走 helpers：先 utf-8，失败回退本地代码页，最后 errors=replace。
- **关联**：`R2`

## 建模（3 条）

### PF-020 没有 oracle 的用例等于空转

- **分类**：`modeling_gap`（模型表达不了现实）　**状态**：已修　**计入适配器精度**：否 → `scope_exclusion`
- **现象**：用例抽取完成、覆盖率好看，但执行后无法判定对错，回归价值为零。
- **根因**：用例资产只描述"做什么"，判定规则（断言/快照/契约校验）没有作为一等资产建模。
- **证据**：`spec/nodes/order.yaml:134`、`schema/registry.yaml:112`
- **影响**：覆盖率虚高，团队误以为风险已覆盖。
- **解法**：R1/R2/R6 已落地：ORAC- 作为一等资产（assert / contract 两类），ASSERTS 挂到 case/script； kb run 对"无 oracle 的用例直接 skip、不进分母"（D-3），判定覆盖率从此可计算。 实测：无 oracle 的用例在 --dry-run 里显示 skipped_no_oracle=1，不会混进 pass。
- **建议**：短期——覆盖率必须分两列：用例覆盖 / 判定覆盖。；长期——把 oracle 缺失计入质量债，按域排队补齐。
- **关联**：`E002`、`R1`、`R6`

### PF-021 数据管道仓里事件语义不成立

- **分类**：`modeling_gap`（模型表达不了现实）　**状态**：接受为已知限制　**计入适配器精度**：否 → `scope_exclusion`
- **现象**：给每个 SQL 任务编一个 EV- 节点，图很漂亮但没人用。
- **根因**：模型主干假设"角色发起业务事件"，而数据/算法仓的主干是 pipeline → dataset → contract。
- **证据**：`schema/registry.yaml:155`
- **影响**：硬套会产出大量无意义资产，稀释知识库可信度。
- **解法**：接受：这类仓按能力矩阵降级接入，只做接口/契约级资产，或扩展 pipeline 类型。
- **建议**：短期——接入前先问"这个仓有没有事件语义"。；长期——registry 支持项目级扩展（pipeline/dataset），但需评审。
- **关联**：`PF-025`

### PF-022 跨域引用缺少归属边导致 E010

- **分类**：`modeling_gap`（模型表达不了现实）　**状态**：接受为已知限制　**计入适配器精度**：否 → `scope_exclusion`
- **现象**：两个域之间有一条 TRIGGERS 边，报"跨域引用未声明 BELONGS_TO"。
- **根因**：跨域关系需要显式归属（谁属于谁），模型只给了边没给归属。
- **证据**：`schema/registry.yaml:167`、`kb/validate.py:306`
- **影响**：多域仓库接入时大量误报，或被迫关闭规则。
- **解法**：接受：以 BELONGS_TO 表达归属；E010 仅在域注册表存在时启用（见 PF-007）。
- **建议**：短期——跨域先建归属，再建交互。；长期——多域场景需要 workspace 层统一管理中台域。
- **关联**：`E010`

## 组织 / 流程（7 条）

### PF-023 前端无 testid，定位契约整体缺失

- **分类**：`convention_gap`（仓库缺少可抽取约定）　**状态**：治理中　**计入适配器精度**：否 → `coverage_ceiling`
- **现象**：`views/*.vue` 全是 `class="btn btn-primary"`，没有 `data-testid`、没有 `ref`，定位器产出为 0。
- **根因**：团队没有"可测试性契约"约定，选择器只能依赖样式类名，改样式即失效。
- **证据**：`external:F:/AI_Pro_04/frontend/src/views/MembersView.vue:51`
- **影响**：前端资产可达上限为 0。这是组织问题，**不计入适配器精度**，单列 coverage_ceiling。
- **解法**：已产出清单驱动：kb probe --frontend <src> 输出 locator-gap.csv（含 P0/P1/P2 与建议 testid），并上 CI 门禁 2（P0 数不增长）。AI_Pro_04 实测：47 个候选元素中 33 个已可用 getByRole/getByLabel 定位，真实缺口仅 14 个（P0 10 / P1 4）。
- **建议**：短期——先补 20 个高频 testid，再谈 UI 自动化。；长期——把"可测试性"写进前端 PR 检查项（缺 testid 的新增交互不予合入）。
- **关联**：`coverage_ceiling`、`D1`

### PF-024 前端调用集中封装，页面归属需 import 图

- **分类**：`convention_gap`（仓库缺少可抽取约定）　**状态**：已修　**计入适配器精度**：否 → `coverage_ceiling`
- **现象**：视图里没有 axios，调用全在 `src/api/*.js`；即使扫到调用也无法归属页面。
- **根因**：团队用 api 层统一封装（好实践），但适配器假设“调用写在视图里”。
- **证据**：`external:F:/AI_Pro_04/frontend/src/api/loans.js:4`
- **影响**：CALLS 边缺失，页面与接口的链路断开。
- **解法**：已修（随 PF-011）：vue.py:191 已实现 import 图回填 page_route（`module_to_pages` 映射 + `page_for()` 函数），api 模块文件经 import 图关联到引用它的页面路由。
- **建议**：短期——调用归属要靠 import 图，不要靠目录猜。；长期——前端约定"api 模块按域命名"，可显著提高归属准确率。
- **关联**：`D2`、`PF-011`

### PF-026 文档标题带中文注解，金标准解析需归一化

- **分类**：`doc_defect`（文档与代码不一致）　**状态**：已修　**计入适配器精度**：否 → `doc_drift_count`
- **现象**：`### POST /api/loans（借书）` 被解析成路径 `/api/loans（借书）`，金标准与代码对不上。
- **根因**：金标准解析按"标题行剩余部分"取路径，未限制合法路径字符集。
- **证据**：`external:F:/AI_Pro_04/docs/API.md:255`
- **影响**：3 条接口被误判为漏抽（假 FN）。
- **解法**：已修：路径只取 `[A-Za-z0-9_{}/.-]` 字符集。
- **建议**：短期——解析文档时先定义"值域"，再取子串。；长期——文档模板化（固定标题格式），可免去归一化逻辑。
- **关联**：`D4`

### PF-027 金标准与适配器同源会低估误差

- **分类**：`doc_defect`（文档与代码不一致）　**状态**：已修　**计入适配器精度**：否 → `measurement_bias`
- **现象**：若金标准复用适配器的解析函数，两边同错同对，recall 恒为 1。
- **根因**：度量实现与被测实现共享代码路径，误差相关。
- **证据**：`tools/retest.py:1`
- **影响**：复测结论不可信，属于"自证清白"。
- **解法**：已修：金标准用独立实现（行扫描 + 不同正则），并在台账记录该约束。
- **建议**：短期——金标准必须是独立实现，哪怕更笨。；长期——关键指标建议双实现交叉验证，差异条目进人工仲裁。
- **关联**：`D5`

### PF-028 抽样表 evidence 行号偏移，人工对账会被带偏

- **分类**：`doc_defect`（文档与代码不一致）　**状态**：已修　**计入适配器精度**：否 → `measurement_bias`
- **现象**：samples.csv 里 10 条 DTO 字段的证据行指向字段上方 1~3 行的注解或空行， 其中 4 条直接越界（BookRequest.java:78，文件只有 49 行）； STATE-TRANS / GUARD 条目只有文件名、没有行号。人工对账时 11 条被迫填 UNKNOWN。
- **根因**：金标准解析用“开括号基准行 + body 相对行号”，但 body 从 `{` 之后开始， 换行后 splitlines() 第 1 行已是下一行，基准被重复计算导致整体 +3 行； 另有一批样本生成时未附带行号。
- **证据**：`tools/retest.py:143`、`tests/test_evidence_quality.py:47`
- **影响**：11/50 条无法判定（UNKNOWN 22%），直接削弱基线可信度； 更糟的是人工可能据此把正确预测误判为 FP。
- **解法**：改为“字符偏移一次换算行号”（text[:offset].count(NEWLINE) + 1）； 新增 tests/test_evidence_quality.py 强制 evidence 可定位、行号不越界、行内容与样本种类相符。 实测：修正后 DTO 10/10 行号命中字段声明行，且抽取值与源码类型完全一致。
- **建议**：短期——证据行号由脚本生成并由脚本校验，禁止手写。；长期——把“证据可定位 + 行内容匹配”作为抽样生成的验收门禁，不匹配即构建失败。
- **关联**：`D4`、`measurement_bias`

### PF-031 探针若只认 testid，会把 role/label 误报成缺口

- **分类**：`convention_gap`（仓库缺少可抽取约定）　**状态**：已修　**计入适配器精度**：否 → `coverage_ceiling`
- **现象**：初版探针把 `<button>续借</button>` 这类原生按钮也报成 P0 缺口（47 个候选 47 个缺口）， 会诱导团队给"本来 getByRole 就能定位"的元素加 testid，纯属制造噪音。
- **根因**：判据只检查 data-testid 是否存在，没有实现 Testing Library 的查询优先级（role/label 优先）。
- **证据**：`kb/probe.py:150`、`docs/TESTID-GUIDE.md:8`
- **影响**：缺口清单注水，真实债务（v-for 重复按钮）被淹没。
- **解法**：按 role+可访问名唯一性、label[for]、隐式 label（被 <label> 包裹）依次判定； 只有都不可用时才报缺口。实测 AI_Pro_04：47 候选 -> 33 已稳定 -> 仅 14 个真缺口。
- **建议**：短期——探针必须先剔除"已能用 role/label 定位"的元素。；长期——缺口清单的信噪比决定它会不会被用；宁可少报，不要注水。
- **关联**：`PF-023`

### PF-032 一刀切禁动态 testid 会误伤枚举派生写法

- **分类**：`convention_gap`（仓库缺少可抽取约定）　**状态**：已修　**计入适配器精度**：否 → `coverage_ceiling`
- **现象**：规则写成「禁止 :data-testid 任何动态绑定」后，`loans-tab-${tab.value}` 这种 由常量枚举派生的写法被拦下，团队只能退回逐字面量三元表达式或关掉规则。
- **根因**：只按"是否动态"判断，没有区分「枚举派生（取值集合可穷举）」与「索引/运行时 id 派生（不可预知）」。
- **证据**：`kb/probe.py:151`、`docs/TESTID-GUIDE.md:96`
- **影响**：规则过严 -> 被关闭；过松 -> 出现 `row-${index}` 这种废 testid。
- **解法**：ESLint 侧放行模板字符串形态（selector 用 :not([value.expression.type='TemplateLiteral'])）； 探针侧两级判定：插值主变量命中 value/status/type 等 -> 自动放行； 单标识符 -> 必须显式 `kb-probe:allow-enum-testid <变量名>` 白名单；索引/id -> 一律 P0。
- **建议**：短期——判据取"取值集合能否穷举"，而不是"是否动态"。；长期——lint 管形态，探针管语义，两层配合才能既不误伤也不放水。
- **关联**：`PF-023`、`PF-031`

## 运维 / 工具链（1 条）

### PF-025 无静态 OpenAPI，契约获取依赖运行时

- **分类**：`convention_gap`（仓库缺少可抽取约定）　**状态**：接受为已知限制　**计入适配器精度**：否 → `coverage_ceiling`
- **现象**：仓里只有 springdoc，没有提交 openapi.json；接口契约只能启动应用后从 /v3/api-docs 拉。
- **根因**：契约被当作"运行时产物"，而不是"入库资产"。
- **证据**：`external:F:/AI_Pro_04/backend/pom.xml:47`
- **影响**：无法在 CI 里离线做契约校验；知识库依赖"能跑起来"。
- **解法**：接受：本期走静态源码抽取；建议把 /v3/api-docs 产物在发布流水线落盘并入库。
- **建议**：短期——发布时导出 openapi.json 并提交，作为契约基线。；长期——契约文件纳入版本控制后，可直接驱动 kb build 与契约测试。
- **关联**：`coverage_ceiling`

## 维护约定

- 新增条目：ID 顺延，`status=open`，必须带 `evidence`（`file:line` 或 `external:<path>:<line>`）。
- 修完：`status` 改 `fixed`，`fix` 写清做法，并补一条回归测试。
- 接受为限制：`status=accepted`，必须给 `proxy_metric`，不允许"默默放宽"。
- 修改后跑 `py -3 -m pytest tests/test_pitfalls.py tests/test_evidence_quality.py -q`，MD 与 YAML 必须同时更新。
