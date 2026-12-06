# 抽取器（Adapter）契约 v1.0

**一句话**：适配器只回答"仓库里事实是什么"（facts），不回答"库里该有什么节点"（nodes）。建模逻辑只有一份，写在合成器里。

```
repo(Java/Python/Vue/...)  ──adapter──>  facts.json  ──synthesizer──>  spec/*.yaml
                                              │                            │
                                        schema/facts.schema.json    schema/node|edge.schema.json
```

为什么必须拆这一层：

| 不拆（每个语言直接产节点） | 拆（先产 facts） |
|---|---|
| 加一门语言 = 复制一遍 ID 规则、证据规则、有效期规则 | 加一门语言 = 只写一个 adapter |
| 同一个 Spring 接口，Java 适配器和流量适配器产出两个节点，冲突 | 两者都产 `http_route` fact，由合成器合并 |
| 建模规则改一次，要改 N 个地方 | 改一次，全体生效 |
| 无法评测"抽取质量" | facts 层可直接算 precision/recall |

---

## 1. Adapter CLI 契约

```bash
kb-extract --adapter spring \
           --root ./services/order \
           --domain order \
           --commit $(git rev-parse HEAD) \
           --out .kb/facts/order.spring.json \
           [--include src/main/java/**] [--exclude **/generated/**] \
           [--openapi ./apis/order.openapi.yaml] \
           [--jobs 8]
```

| 规则 | 要求 |
|---|---|
| 输入 | 只读仓库，**禁止修改任何源文件** |
| 输出 | 单个 `facts.json`（符合 `schema/facts.schema.json`），stdout 不输出数据 |
| 确定性 | 相同 commit + 相同配置 → 字节一致（facts 按 `fact_id` 排序，禁止时间戳） |
| 幂等 | `fact_id` 由 `kind + evidence + attrs` 哈希得出，重跑不产生新 ID |
| 降级 | 识别不了的语法/框架，写进 `degraded.missing_capabilities`，**不许静默跳过** |
| 证据 | 每条 fact 至少 1 条 evidence；代码类必须 `file + line + snippet_hash` |
| 退出码 | `0` 成功 / `1` 部分失败（有 degraded，但 facts 可用）/ `2` 用法错 / `3` 环境错 |

> `snippet_hash` = 该行/该符号**归一化后**（去空白、去注释）内容的 sha256。它是漂移检测（E006）的唯一依据，必须算。

---

## 2. 能力声明（capability negotiation）

adapter 必须在输出里声明自己能产出什么、覆盖多少：

```json
"adapter": {
  "name": "spring",
  "version": "0.4.2",
  "language": "java",
  "frameworks": ["spring-boot", "spring-mvc", "spring-security"],
  "capabilities": ["http_route", "schema_def", "state_enum", "guard", "db_table", "dependency"],
  "coverage": { "http_route": 0.96, "guard": 0.82, "state_enum": 0.9, "schema_def": 0.88 }
}
```

合成器据此决定：

- 缺 `http_route` → 该域不生成 `api` 节点，`IMPLEMENTS` 边无法建立，标记域级 `degraded`
- `coverage < 0.7` → 该类型产出的节点默认 `confidence=medium`，进人工校准队列
- 有 `traffic_sample` 但无 `http_route` → 允许用流量反推 `api`（confidence 最高 medium）

---

## 3. Facts 类型 × 语言/框架 来源

| fact kind | Java | Python | Vue / TS | Go |
|---|---|---|---|---|
| `http_route` | `@RestController`/`@RequestMapping`/`@GetMapping` | FastAPI `@router.get`、Django `urls.py`、Flask `@bp.route` | — | gin/echo 路由注册 |
| `schema_def` | DTO + Bean Validation；JPA Entity | pydantic `BaseModel`；DRF `Serializer` | TS `interface`/`zod` | struct tags |
| `state_enum` | `enum` + setter/守卫 | `Enum` + 状态机库 | — | 常量 + 方法 |
| `guard` | `@PreAuthorize`、`if (state != X) throw` | `Depends(...)`、权限类、`if` | 路由 `beforeEach` | 中间件（含状态迁移 → 事件回连） |
| `db_table` | JPA/MyBatis 注解、DDL | SQLAlchemy/Alembic、DDL | — | DDL |
| `ui_route` | — | — | vue-router `routes`、react-router | — |
| `ui_locator` | — | — | `data-testid`、`aria-label`、`<!-- @locator 中文名 -->` | — |
| `ui_call` | — | — | axios/fetch 调用 + 常量拼接 | — |
| `async_channel` | `@KafkaListener`/`@RabbitListener` | Celery task、Kafka consumer | — | channel 订阅 |
| `dependency` | `pom.xml`/`build.gradle` | `pyproject.toml`/`requirements.txt` | `package.json` | `go.mod` |
| `traffic_sample` | （独立采集器，非语言适配器） | 同左 | 同左 | 同左 |
| `test_case` / `test_script` | JUnit 注解 | pytest 收集 | Playwright/Cypress | go test |

合成器规则示例（声明式，写在 `registry.synthesis`）：

| 事实组合 | 产出 |
|---|---|
| `http_route` | `api` 节点（method/path 进 props） |
| `http_route` + 命名命中事件词表 | `api` + `IMPLEMENTS → event` |
| `ui_route` + `ui_locator` | `page` + `locator` + `LOCATES` |
| `ui_call` 的 url 匹配到 `api.path` | `CALLS`（page → api） |
| `guard(auth)` 命中 `http_route.handler_ref` | `AUTHORIZES`（role → event） |
| `state_enum.transitions` + 调用图回连 | `state` 节点 + `GUARDS`（assert = 条件表达式） |
| `test_case` + 覆盖字段 | `case` + `COVERS` |

---

## 4. 语言/框架能力矩阵（现实预期）

| 语言 | 框架 | 自动可得的资产 | 典型覆盖率 | 适配成本 |
|---|---|---|---|---|
| **Java** | Spring Boot | api、event、schema、state、guard、db_table | **85~95%** | 5~8 人日 |
| Java | Dubbo / Feign | api（RPC）、dependency | 70% | +2 人日 |
| **Python** | FastAPI | api、schema(pydantic)、guard(Depends)、event | **80~90%** | 3~5 人日 |
| Python | Django + DRF | api（`urls.py` 间接，需解析 include）、serializer、permission | **65~75%** | 4~6 人日 |
| Python | Flask | api（装饰器）、marshmallow | 60~70% | 2~3 人日 |
| **TS/JS** | NestJS | api、schema(class-validator)、guard | 75~85% | 4~6 人日 |
| TS/JS | Express/Koa | api（路由注册，字符串拼接易漏） | 50~65% | 2~3 人日 |
| **Vue** | Vue 3 + vue-router | page、locator、ui_call | **70~85%** | 3~4 人日 |
| Vue | Vue 2 + vue-router | 同上（选项式 API，定位器需 `ref`/`$refs` 规则） | 65~80% | 3~5 人日 |
| React | react-router | page、locator、ui_call | 70~85% | 3~4 人日 |
| Go | gin/echo + protobuf | api、schema(proto)、dependency | 60~75% | 3~5 人日 |

合计经验：**Java + Python + Vue/React 四种适配器能覆盖企业里 80%+ 的业务仓**。Go/Kotlin/C# 属于加分项。

---

## 5. 各语言必须知道的"坑"（写进适配器规则表，不要靠模型猜）

### Java / Spring
- 路径可能来自**类级 `@RequestMapping` 前缀 + 方法级拼接**，必须合并，不能只看方法注解。
- `@PreAuthorize("hasRole('FINANCE')")` 是字符串表达式 → 解析成 `guard(expression)`，不要试图求值。
- 状态迁移常见写法是 `order.setStatus(APPROVED)` 而非状态机 → 用"setXxx(常量)"配对法推导 `transitions`。
- 推导出的迁移必须**回连到事件**，否则改 Service 时影响面为 0：
  1. 记录宿主方法 `OrderService#approve`
  2. 用字段类型（`private final OrderService orderService;`）建迷你符号表，找到调用它的 Controller 方法
  3. 产出 `guard(state)` fact，`applies_to = OrderController#approve`（= api 的 `handler_ref`）
  4. 合成器建 `GUARDS(state → event)`
  调用链不通时**按同名兜底且降为 `medium`**，两者都无则记 `degraded`，不猜。
- Lombok/MapStruct 生成的方法没有源码行 → 只能给 `confidence: medium`。

### Python
- Django 的 URL 是**间接的**（`path('orders/', include('order.urls'))`），必须做两段拼接；漏了会大面积丢接口。
- FastAPI 的 `Depends(get_current_user)` 是**权限证据**，但要区分认证与授权，别一概标成 auth。
- 装饰器可能在运行时动态拼路径（`APIRouter(prefix=...)`），静态解析不到就降级，**不要猜**。
- 类型注解常缺失 → `schema_def.fields[].type` 允许 `"unknown"`，但必须保留字段名。

### Vue / React
- `data-testid` 是最强契约；其次 `aria-label`/`role`；`class` 一律不当选择器（会漂移）。
- 路由懒加载 `component: () => import('...')` → 需要解开成组件路径。
- `axios.get(\`/orders/${id}\`)` 是模板字符串 → 归一化成 `/orders/{id}` 才能和 `api.path` 匹配。
- 动态 `v-if` 渲染的节点，定位器要标 `attrs.conditional: true`，执行层不能假定存在。

### 通用
- 反射 / 元编程 / DI 容器 / 字符串拼 URL / 注解处理器生成代码 → **静态抽取不到的，一律交给流量（`traffic_sample`）兜底**，并在 `degraded` 里写明。

---

## 6. 合成器（synthesizer）的职责边界

合成器是**语言无关**的唯一建模处，只做四件事：

1. `facts → node`：按 `subject_hint` + registry 前缀生成 `id`，按 registry 填必填 props
2. `facts → edge`：按 §3 的规则表建边，端点类型冲突记 `E005`
3. **合并与裁决**：同一语义多来源（code / openapi / traffic）按 `source_precedence` 定 confidence，冲突标 `disputed`
4. **降级标注**：把 adapter 的 `coverage` 翻译成节点级 `confidence` 与域级 `degraded`

合成器**不做**：解析源码、调用大模型、执行测试。它必须是纯函数：`(facts[], registry) → (nodes[], edges[])`，可重放、可单测。

---

## 7. Adapter 验收标准（不达标不许接入）

| # | 项 | 标准 |
|---|---|---|
| 1 | 确定性 | 同一 commit 跑两次，`facts.json` 字节一致 |
| 2 | 证据完整 | `code` 类 fact 100% 带 `snippet_hash` |
| 3 | 精度 | 人工抽样 50 条，**precision ≥ 0.90**（宁少勿错） |
| 4 | 召回 | 与 50 条人工标注对比，**recall ≥ 0.75**，低的部分写进 `degraded` |
| 5 | 崩溃率 | 遇到无法解析的语法必须跳过并记录，**不许抛异常中断** |
| 6 | 性能 | 10 万行代码 < 90s（单核基准，`--jobs` 可线性加速） |
| 7 | 只读 | 跑完 `git status` 必须干净 |

验收仓库：每个 adapter 自带一个 `fixtures/<lang>-golden/` 小仓库 + 期望 `facts.json`，进 CI 做回归。

---

## 8. 落地顺序（按 ROI）

| 顺序 | 适配器 | 理由 |
|---|---|---|
| 1 | `openapi`（不是语言适配器） | 一份文件换一整域接口，成本最低、精度最高 |
| 2 | `spring` | 企业存量最大，覆盖率最高 |
| 3 | `vue` 或 `react` | 打通 UI 侧 `page/locator`，链路才完整 |
| 4 | `fastapi` / `django` | Python 仓常见，FastAPI 先做 |
| 5 | `traffic`（独立采集器） | 补反射/动态拼接的缺口，同时提供 oracle 素材 |
| 6 | `nestjs` / `gin` | 按实际仓库分布补 |

前 4 个做完，Java + Python + 前端三类业务仓就能共用同一套 `spec/`、同一套 `kb check`、同一套 CI 门禁。
