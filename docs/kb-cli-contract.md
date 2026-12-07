# KB CLI 契约 v1.0

资产层知识库的命令行契约。**先定契约，再写采集器**——任何抽取器只要遵守本文件，就能被同一套 CI、同一套看板、同一套 Agent 接口消费。

- 适用对象：`kb` 可执行程序（语言不限：Python / Go / Node 均可）
- 契约编号：`KB-CLI/1.0`
- 配套文件：`schema/node.schema.json`、`schema/edge.schema.json`、`schema/report.schema.json`、`schema/registry.yaml`、`.kb/policy.yaml`

---

## 0. 设计原则（违反任意一条即视为契约破坏）

| # | 原则 | 含义 |
|---|---|---|
| P1 | **确定性** | 相同输入 → 相同输出（字节级，除 `generated_at`）。所有列表必须排序。`--no-timestamp` 时输出完全可 diff。 |
| P2 | **幂等** | 重复执行不产生新版本、不产生新条目。只有 `content_hash` 变化才 `version += 1`。 |
| P3 | **证据优先** | 任何进入报告的问题项都必须带 `evidence[]`（能定位到 file:line / url / sample_id）。 |
| P4 | **非零即失败** | 不要在 stdout 打印 "❌ 失败" 却 `exit 0`。判定只看退出码。 |
| P5 | **不写隐藏状态** | 只允许写 `spec/`、`overrides/`、`reports/`、`.kb/cache/` 四个位置，且 `spec/` 必须可由其余三者重建。 |
| P6 | **降级可感知** | 数据源不可读 = `degraded`，必须显式上报，禁止静默跳过。 |
| P7 | **JSON 兼容子集** | `spec/**.yaml` 必须能无损转 JSON：日期/时间**必须加引号**，禁止 YAML 隐式时间戳、锚点合并、多文档流。否则 schema 校验会因类型不同而假失败。 |

---

## 1. 文件布局

```
repo/
├── spec/                       # 事实源（入库、可 diff、可评审）
│   ├── nodes/<domain>.yaml
│   ├── edges/<domain>.yaml
│   └── index.json              # 由 build 生成：id -> 文件/偏移，供精确查询
├── overrides/                  # 人工校准层（永不覆盖原始抽取，叠加生效）
│   └── <domain>.yaml
├── .kb/
│   ├── policy.yaml             # 阈值与放行策略
│   └── cache/                  # 抽取缓存（可删，删除只会变慢不会变错）
├── reports/                    # 报告产物（CI artifact）
│   ├── check.json / check.md
│   ├── reconcile.json / reconcile.md
│   └── impact.json / impact.md
└── schema/                     # 本契约的 schema 与 registry
```

**规则：`spec/` 里只放 YAML，不放二进制、不放日志、不放截图。** 大对象一律放对象存储，spec 里只留引用（`sample_id` / `url`）。

**YAML 写法约束（P7）**：

```yaml
valid_from: "2026-03-01"          # ✅ 加引号
valid_to: null                     # ✅
updated_at: "2026-05-18T08:30:00Z"
valid_from: 2026-03-01             # ❌ 会被解析成 date 对象，schema 判定失败
```

---

## 2. 通用约定

### 2.1 流

| 流 | 内容 |
|---|---|
| `stdout` | **只有** JSON 信封（`report.schema.json`）。`--format md` 时输出 Markdown。禁止混入进度条/日志。 |
| `stderr` | 人读日志、进度、堆栈 |
| 退出码 | 见 2.3，**唯一的判定依据** |

### 2.2 通用参数

| 参数 | 默认 | 说明 |
|---|---|---|
| `--root <dir>` | `.` | 仓库根。所有路径相对它。 |
| `--format json\|md` | `json` | 输出格式。`md` 仅供人看，CI 必须用 `json`。 |
| `--policy <file>` | `.kb/policy.yaml` | 阈值与放行策略。缺失则用内置默认并在 stderr 警告。 |
| `--jobs <n>` | `min(cpu,8)` | 并发度。结果顺序不受影响（P1）。 |
| `--no-timestamp` | `false` | 省略 `generated_at`，用于 golden 测试与 diff。 |
| `--strict` | `false` | 把 warning / degraded 提升为阻断。 |
| `--quiet` | `false` | 抑制 stderr 进度。 |

### 2.3 退出码（全命令统一）

| 码 | 含义 | CI 行为 |
|---|---|---|
| `0` | 通过（可能含 warning，且未 `--strict`） | 放行 |
| `1` | 存在阻断级问题（error，或被 `--strict` 提升的 warning/degraded） | 阻断 |
| `2` | 用法错误 / 输入非法（参数、路径、policy 格式） | 阻断（属于配置错误，必须修） |
| `3` | 内部错误 / 环境不可用（磁盘、权限、schema 读取失败） | 阻断（不可降级） |
| `4` | **降级完成**：部分数据源不可读，其余校验已执行 | 默认放行 + 告警；`--strict` 时变 `1` |

> `4` 是一个刻意的设计：上游系统挂了不应该让整条流水线红，但也绝不能假装通过。

### 2.4 输出信封

严格遵循 `schema/report.schema.json`。最小示例：

```json
{
  "schema_version": "1.0",
  "command": "check",
  "status": "fail",
  "generated_at": "2026-05-20T09:12:33Z",
  "root": "/repo",
  "scope": { "changed_only": true, "base": "origin/main", "head": "HEAD", "domains": [] },
  "summary": {
    "checked": 1284,
    "errors": 2,
    "warnings": 1,
    "by_code": { "E006": 2, "W101": 1 },
    "metrics": { "evidence_completeness": 0.982, "low_confidence_ratio": 0.041 }
  },
  "items": [
    {
      "code": "E006",
      "severity": "error",
      "message": "spec 与源码漂移：OrderService.java:128 的 snippet_hash 不匹配",
      "subject": { "type": "node", "id": "EV-ORDER-APPROVE" },
      "path": "spec/nodes/order.yaml",
      "pointer": "/nodes/0",
      "evidence": [
        { "file": "src/main/java/com/demo/order/OrderService.java", "line": 128, "commit": "9f2c1ab" }
      ],
      "hint": "运行 `kb build --domain order --write` 重新抽取；行号变化可用 `--lenient` 忽略",
      "blocking": true
    }
  ],
  "degraded_sources": []
}
```

排序规则（P1）：`severity(error<warning<info)` → `code` → `subject.type` → `subject.id` → `path`。

---

## 3. `kb build` —— 抽取 / 生成 spec

```bash
kb build --domain order \
         --backend ./services/order/src \
         --frontend ./web/src \
         --openapi ./apis/order.openapi.yaml \
         --traffic ./captures/order/*.har \
         --out spec \
         --write
```

| 参数 | 说明 |
|---|---|
| `--domain <d>` | 必填。一次只处理一个域，避免跨域耦合。 |
| `--backend / --frontend` | 源码根，触发 AST 抽取。 |
| `--openapi <f>` | 契约文件；无契约时用 `--traffic` 反推。 |
| `--traffic <glob>` | 流量样本，采样+脱敏后聚合。 |
| `--write` | 写盘。**默认 dry-run，只输出 diff**（安全默认值）。 |
| `--lenient` | 忽略纯行号变化（`snippet_hash` 仍是硬校验）。 |
| `--check` | 等价于 dry-run + 与现有 spec 对比，不一致退出 `1`。 |

行为：抽取 → 应用 `overrides/` → schema 校验 → 计算 `content_hash` → 与现值比对 → 仅在 `--write` 时落盘。

退出码：`0` 一致或已写入；`1` `--check` 发现不一致；`3` 源码不可读。

---

## 4. `kb check` —— 一致性门禁（最核心）

```bash
kb check [--changed-only --base origin/main] [--scope domain:order] [--lenient] [--strict]
```

### 4.1 执行顺序（固定，保证可复现）

1. 加载 `schema/*.schema.json` + `schema/registry.yaml`
2. 解析 `spec/**/*.yaml`（YAML 语法 → JSON Schema）
3. 应用 `overrides/`（叠加，不改原始）
4. 建索引：`id -> node`，`(from,predicate,to) -> edge`
5. 语义校验（ID/端点/证据/生命周期/冲突）
6. 一致性校验（对源码重算 `snippet_hash`，按需）
7. 图校验（孤儿、可达性、覆盖率口径）
8. 按 policy 判定 → 输出信封

### 4.2 规则表（**错误码是契约，禁止重编号**）

**Errors（默认阻断）**

| 码 | 名称 | 判定 | 修复 |
|---|---|---|---|
| `E001` | `SCHEMA_INVALID` | YAML 解析失败或 JSON Schema 不通过 | 按 `pointer` 修字段 |
| `E002` | `EVIDENCE_MISSING` | `source.refs` 为空，或 ref 缺定位信息 | 补 file+line / url / sample_id || `E003` | `ID_INVALID` / `ID_DUPLICATE` | 不符合 `id_rules.regex`，或同 ID 出现多次 | 按 registry 改 ID；重复则合并 |
| `E004` | `REF_DANGLING` | 边的 `from`/`to` 指向不存在的节点 | 先建节点或删边 |
| `E005` | `PREDICATE_ENDPOINT_INVALID` | 端点类型不在 `predicates.<P>.from/to` 内 | 修正谓词或类型 |
| `E006` | `DRIFT_DETECTED` | 源码 `snippet_hash` 与 spec 不一致 | `kb build --write`；行号变化用 `--lenient` |
| `E007` | `LIFECYCLE_INVALID` | `active` 却有 `valid_to`；`deprecated` 却无；`valid_from > valid_to` | 修正状态与有效期 |
| `E008` | `DISPUTE_INCOMPLETE` | `status=disputed` 缺 `dispute`，或缺竞争证据 | 补 `dispute.reason/raised_at` |
| `E010` | `DOMAIN_SCOPE_VIOLATION` | `domain` 未注册，或跨域引用未在 `BELONGS_TO` 中声明 | 补 `DOM-*` 节点或加归属边 |
| `E011` | `EXTERNAL_ID_CONFLICT` | 同一 `external_ids` 的 `(system,key)` 映射到多个节点 | 合并或纠错 |

**Warnings（默认不阻断，`--strict` 时阻断）**

| 码 | 名称 | 判定 |
|---|---|---|
| `W101` | `LOW_CONFIDENCE_UNREVIEWED` | `confidence=low` 且 `review` 超期（默认 7 天） |
| `W102` | `EXPIRED_ASSET` | `valid_to` 已过但仍 `active` |
| `W103` | `COVERAGE_GAP` | `requirement` 无任何 `COVERS` 入边 |
| `W104` | `STALE_LOCATOR` | `locator` 近 N 次执行失效率 > 阈值 |
| `W105` | `AMBIGUOUS_GLOSSARY` | 一个术语 `REFERS_TO` 多个实体 |
| `W106` | `EVIDENCE_HASH_WEAK` | `code` 类证据缺 `snippet_hash` |
| `W107` | `ORPHAN_ASSET` | 节点既无入边也无出边（可由 policy `ignore` 豁免） |

**补充规则（实现期明确）：**

- `E002` 的"弱证据不得 high"只适用于**强证据型节点**（`registry.evidence_rules.strong_required_types`：api/event/resource/page/locator/state/role/system/env/domain）。用例、oracle、需求、术语以人工确认为权威来源，弱证据允许 `high`。
- ID 末尾允许 `-NN` 序号段（最多 3 位），用于同名不同实例；其余段必须 `[A-Z]` 开头。

### 4.3 增量模式

- `--changed-only`：用 `git diff --name-only <base>...HEAD` 得到变更文件，**反向映射**到受影响节点（含 1 跳邻域），只校验这些节点 + 其边。
- 增量模式**不允许**跳过 `E004`（悬空）与 `E011`（外部 ID 冲突），这两类必须全量校验——它们正是"局部改动引发全局断裂"的来源。
- 全量 `check` 每晚跑一次，作为增量的兜底。

### 4.4 性能目标（应写进 SLA）

| 规模 | 目标 |
|---|---|
| 1 万节点 / 3 万边 | 全量 < 10s |
| 5 万节点 / 15 万边 | 全量 < 45s |
| 任意规模 | 增量 < 5s |

达不到就先查缓存与并发，而不是先降校验强度。

---

## 5. `kb reconcile` —— 对账 / 腐烂检测

```bash
kb reconcile --domain order --write --fail-on-orphan
```

与 `check` 的分工：**`check` 判"这份 spec 本身对不对"；`reconcile` 判"这份 spec 和现实世界还对不对"。**

### 5.1 分类（输出 `items[].code`）

| 码 | 含义 | 判定方式 |
|---|---|---|
| `ORPHAN` | 库里有，代码/契约里已不存在 | 全量重扫源码，反查节点 ID |
| `MISSING` | 代码里有，库里没有 | 重扫结果 - 现有节点 |
| `STALE` | 存在但内容已变 | `content_hash` 变化 |
| `EXPIRED` | 超过有效期 | `valid_to < today` |
| `LOW_CONFIDENCE` | 长期低置信未复核 | `confidence=low` 且 `review.due` 超期 |
| `UNLINKED` | 链路缺口 | 需求无 `COVERS` / 用例无 `DERIVED_FROM` / 脚本无 `EXECUTES` / 缺陷无 `CAUSED_BY` |
| `CONFLICT` | 多源不一致 | 按 `source_precedence` 比较同一语义的多条证据 |

### 5.2 输出

- `reports/reconcile.json`（信封，`command=reconcile`）
- `reports/reconcile.md`（人读，按"必须本周修 / 可排期 / 可豁免"三档分组）
- `summary.metrics` 必须含：`orphan_count`、`missing_count`、`stale_count`、`unlinked_ratio`、`avg_asset_age_days`

### 5.3 退出码

- 默认：发现任何分类都是 `0`（对账是体检，不是门禁）
- `--fail-on <code[,code]>`：命中指定分类 → `1`
- policy 里 `reconcile.fail_on_threshold: true` 且 `thresholds.orphan_count_max` 超限 → `1`（默认 `false`）

### 5.4 `--write` 的语义

`reconcile --write` **只做标记，不删除、不改写证据**：

1. 给 `ORPHAN` 打 `status: deprecated` + `valid_to=today`（已 deprecated 的不再重复报）
2. 给 `UNLINKED` / 需要复核的节点补 `review` 条目（`queue: evidence`）
3. 同步 `content_hash` / `version` / `updated_at`

**刻意不做**：改写 `STALE` 的 `content_hash`——那会掩盖漂移，让 `E006` 永远无法触发。内容更新只能走 `kb build --write`。

**不删除任何节点。** 删除只能由人显式执行 `kb gc --ids ...`，且必须留审计记录。

---

## 6. 策略文件 `.kb/policy.yaml`

```yaml
policy_version: 1

# 触发阻断的错误码（缺省 = 全部 E 码）
fail_on: [E001, E002, E003, E004, E005, E006, E007, E008, E010, E011]
# 提升为 warning 的（想临时放过某条规则时用，必须写明原因和到期日）
downgrade:
  - code: E010
    until: 2026-07-01
    reason: "新域 onboarding，两个月内补齐归属边"
# 完全忽略（只允许 warning 码）
ignore:
  - code: W107
    subject_glob: "TERM-*"
```

## 6.1 阈值（`reconcile` / 指标用）

```yaml
thresholds:
  evidence_completeness: 0.95      # 有强证据的节点占比下限
  low_confidence_ratio_max: 0.10
  orphan_count_max: 0
  stale_days_max: 7
  unlinked_ratio_max: 0.20         # 需求/用例/脚本链路缺口上限
  requirement_mapping_min: 0.60    # 需求->用例映射率下限
  locator_failure_rate_max: 0.05

reconcile:
  write_deprecations: true
  fail_on_threshold: true

check:
  drift:
    require_snippet_hash: true     # false 时 W106 不触发
    lenient_lines: false
```

---

## 7. `kb impact` —— 变更影响面（供 Agent 调用）

```bash
kb impact --base origin/main --head HEAD --format json
kb impact --files src/main/java/.../OrderService.java --depth 2
```

输出（信封 + `items`）：

```json
{
  "code": "AFFECTED",
  "subject": { "type": "node", "id": "EV-ORDER-APPROVE" },
  "message": "被 OrderService.java:128 影响（2 跳内）",
  "evidence": [{ "file": "src/main/java/com/demo/order/OrderService.java", "line": 128 }],
  "hint": "应测用例：CASE-ORDER-APPROVE-MAIN, CASE-ORDER-APPROVE-CONFLICT；历史缺陷：DEF-ORDER-1042"
}
```

规则：**只输出带证据的结论**；停在 `depth` 跳；跨域结果需 `--allow-cross-domain`。

---

## 7.5 `kb run` —— 执行 + 判定（接口域，pytest 载体）

```bash
kb run --case CASE-ORDER-APPROVE-MAIN --contract apis/order.openapi.yaml
kb run --event EV-ORDER-APPROVE
kb run --changed --base origin/main          # 改什么测什么
kb run --suite smoke --dry-run               # 只选不跑
kb run --list                                # 运行历史（不执行）
kb run --diff                                # 对比最近两次（不执行）
```

### 7.5.1 选择器

| 参数 | 含义 |
|---|---|
| `--case ID...` | 按用例选 |
| `--event ID...` | 按业务事件选（经 `COVERS` 反查用例） |
| `--changed --base <ref>` | 按 git 变更选：`base...HEAD` ∪ 工作区，命中的 `SCRIPT-*` 顺 `EXECUTES` 回溯到 `CASE-*` |
| `--depth N` | `--changed` 的图遍历跳数（默认 2） |
| `--contract <file>` | OpenAPI 文件，供 `kind: contract` 的 oracle 使用 |

### 7.5.2 判定（oracle 两类，共用四态）

| kind | 判什么 | 谁写 |
|---|---|---|
| `assert` | 值对不对（`$.state == 'APPROVED'`） | 人写表达式 |
| `contract` | 结构对不对（符合 OpenAPI schema） | 从契约生成 |

**安全红线**：`assert` 表达式走 AST 白名单编译，禁止 import/dunder/属性访问/非白名单函数。
编译失败 → `E012 ORAC_COMPILE_FAILED`，**绝不允许兜底成 pass**。

### 7.5.3 四态与退出码

| 结果 | 含义 | 退出码 |
|---|---|---|
| `pass` | 全部成立 | 0 |
| `skip` | 无 script / 无 oracle / 前置不满足（**不进分母**） | 0 |
| `fail` | 有断言或契约不成立 | 1 |
| `error` | 脚本/环境/契约不可用，未产生有效判定 | **4** |

用法错 → 2；内部错 → 3。

**为什么 `error` 必须是 4 而不是 1**：不区分就会把"环境挂了"算成"产品有 bug"，
这是 flaky 的源头。聚合优先级：`error > fail > pass > skip`。

### 7.5.4 落盘（D-1：只读 spec，不写资产）

```
spec/runs/<domain>.yaml          RUN-* 节点（追加合并，同 id 覆盖）
spec/runs/<domain>.edges.yaml    RAN_AS 边
.kb/runs/<script-id>.json        pytest json-report 原始结果
.kb/runs/<script-id>/*.log       stdout / stderr
```

**绝不修改 `spec/nodes/`**。运行记录是高频易变数据，混进资产会让每次 diff 都在动。

### 7.5.5 失败必须可解释（三段式）

```
ORAC-ORDER-APPROVE-STATE  FAIL
  说明: 审批后状态必须为 APPROVED
  期望: $.state == 'APPROVED'
  实际: $.state = "PENDING"
  证据: POST /api/orders/42/approve -> 200
  溯源: CASE-ORDER-APPROVE-MAIN -> REQ-ORDER-APPROVE
```

没有这三段（期望/实际/溯源）的失败信息，等于没做归因。

### 7.5.6 判定覆盖率（不是用例覆盖率）

`kb run --dry-run` 输出 `skipped_no_script` 与 `skipped_no_oracle`：

- **用例覆盖** = 有用例的事件数 / 事件数
- **判定覆盖** = 有 oracle 的用例数 / 用例数 ← **只有这个能产生结论**

无 oracle 的用例直接 `skip`，不计入任何分母（落地 PF-020）。

---

## 7.6 `kb generate` —— 脚本生成（用例 → pytest 代码）

```bash
kb generate --case CASE-ORDER-APPROVE-MAIN --write
kb generate --case CASE-ORDER-APPROVE-MAIN            # dry-run，输出 JSON
```

| 参数 | 说明 |
|---|---|
| `--case <ID>` | 必填。用例 ID |
| `--domain <d>` | 脚本所属域（默认从 case 节点读） |
| `--write` | 写入脚本文件 + SCRIPT 节点 + EXECUTES 边到 spec |

行为：读 CASE steps/expected + 关联 API（经 COVERS 边）→ 模板生成 pytest 脚本 → `--write` 时写文件 + spec。

**确定性**（P1）：模板驱动，同输入同输出。`generator_version` 写入 `SCRIPT-*.props`。

退出码：`0` 成功；`2` 用法错误（case 不存在）。

---

## 7.7 `kb triage` —— 缺陷归因 + 确认入库

```bash
# 步骤1：从 kb run 失败结果产出 DEF-* 候选
kb triage --run-file reports/run.json --out reports/triage.json

# 步骤2：人工编辑 triage.json，把 confirmed 改为 true

# 步骤3：确认入库
kb triage --confirm reports/triage.json --write
```

| 参数 | 说明 |
|---|---|
| `--run-file <f>` | kb run 的 JSON 输出文件 |
| `--run-id <ID>` | 从 `spec/runs/` 查找的 RUN ID |
| `--confirm <f>` | 确认入库：读取 triage JSON，把 `confirmed=true` 的候选写入 spec |
| `--write` | 与 `--confirm` 配合，实际写入 spec |
| `--format md` | 输出 Markdown 人读报告 |

行为：
- 归因模式（`--run-file`）：读 run 结果 → 提取 fail/error 的 case → 经 COVERS 边回溯 event/api → 产出 DEF-* 候选 + FAILED_IN/CAUSED_BY 边建议
- 确认模式（`--confirm --write`）：读 triage JSON → 过滤 `confirmed=true` → 写入 DEF-* 节点 + 边到 spec

**不自动创建缺陷单**：候选 `confirmed` 默认 `false`，人工确认后才入库。

严重度推断：`error` → P1（环境问题优先）；`fail` → P2（功能缺陷）。

退出码：`0` 成功（含无候选的 skip）。

---

## 7.8 `kb derive` —— 用例推导（图结构驱动 11 种方法论）

```bash
kb derive --from REQ-ORDER-APPROVE --write
kb derive --from REQ-ORDER-APPROVE            # dry-run，输出 JSON
```

| 参数 | 说明 |
|---|---|
| `--from <ID>` | 必填。需求 ID（REQ-*） |
| `--domain <d>` | 用例所属域（默认从 REQ 节点读） |
| `--write` | 写入 spec（CASE 节点 + COVERS/DERIVED_FROM 边） |

行为：读 REQ acceptance_criteria + 查关联 EV/ST/ROLE（经 DERIVED_FROM/GUARDS/AUTHORIZES 边）→ 按 11 种方法论生成 CASE-* 节点。

**方法论**（图结构自动驱动选择）：等价类划分 / 边界值分析 / 场景法 / 状态机测试 / 判定表 / 因果图 / 正交实验法 / 权限矩阵 / 错误推测 / 异常路径 / 契约校验。

**确定性**（P1）：模板驱动，同输入同输出。

退出码：`0` 成功；`2` 用法错误（REQ 不存在）。

---

## 7.9 `kb write-oracle` —— Oracle 编写（自然语言 → assert）

```bash
kb write-oracle --case CASE-ORDER-APPROVE-MAIN --write
kb write-oracle --case CASE-ORDER-APPROVE-MAIN    # dry-run，输出 JSON
```

| 参数 | 说明 |
|---|---|
| `--case <ID>` | 必填。用例 ID |
| `--domain <d>` | oracle 所属域 |
| `--write` | 写入 spec（ORAC 节点 + ASSERTS 边） |

行为：读 CASE expected → 规则映射为 assert 表达式 → AST 白名单编译校验 → 编译通过的生成 ORAC-* 节点 + ASSERTS 边。

**规则映射**：`"状态 = APPROVED"` → `$.state == 'APPROVED'`；`"HTTP 200"` → `$.status == 200`；`"列表非空"` → `len($.items) > 0`。

**安全红线**：编译失败（E012）的 oracle 不入库，绝不兜底。

退出码：`0` 成功；`2` 用法错误。

---

## 8. CI 集成

### 8.1 GitHub Actions

```yaml
name: kb
on: [pull_request]

jobs:
  kb-check:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with: { fetch-depth: 0 }
      - name: kb check (incremental)
        run: kb check --changed-only --base "origin/${{ github.base_ref }}" --format json > reports/check.json
      - name: Upload
        if: always()
        uses: actions/upload-artifact@v4
        with: { name: kb-check, path: reports/ }
```

> 注意：`fetch-depth: 0` 是必须的，否则 `--base` 拿不到 diff。

### 8.2 GitLab CI

```yaml
kb:check:
  stage: test
  script:
    - kb check --changed-only --base "origin/$CI_MERGE_REQUEST_TARGET_BRANCH_NAME" > reports/check.json
  artifacts:
    when: always
    paths: [reports/]
    reports:
      junit: [] # 若提供 --format junit，可挂 JUnit
  rules:
    - if: $CI_PIPELINE_SOURCE == "merge_request_event"
```

### 8.3 kb run（执行 + 判定）

```yaml
# 在 PR 上只跑受影响的用例（--changed），失败即阻断
- name: kb run (affected only)
  if: github.event_name == 'pull_request'
  run: |
    git fetch --no-tags origin "+refs/heads/${{ github.base_ref }}:refs/remotes/origin/${{ github.base_ref }}"
    kb run --changed --base "origin/${{ github.base_ref }}"            --contract apis/order.openapi.yaml            --timeout 600
```

退出码语义与门禁的对应：

| 退出码 | CI 行为 |
|---|---|
| 0 | 放行（pass 或全 skip） |
| 1 | **阻断**（真实失败） |
| 2 / 3 | 阻断（配置或工具问题，必须修） |
| **4** | **默认放行 + 告警**（环境问题）；想严格时加 `--strict-error` |

> `4` 单独存在的意义：环境挂了不该让流水线红，但也绝不能假装通过。

### 8.4 pre-commit（只跑快路径）

```yaml
- repo: local
  hooks:
    - id: kb-check-fast
      name: kb check (schema + id only)
      entry: kb check --changed-only --no-drift --no-timestamp
      language: system
      files: ^(spec|overrides)/.*\.ya?ml$
      pass_filenames: false
```

`--no-drift` 跳过源码重算（<2s），完整校验留给 CI。

### 8.5 判定矩阵

| 场景 | 命令 | 失败即 |
|---|---|---|
| 本地提交 | `kb check --changed-only --no-drift` | 阻止提交 |
| PR | `kb check --changed-only --base <target>` | 阻止合并 |
| 主干 | `kb check` 全量 | 阻止发布 |
| 每周 | `kb reconcile --write` | 告警 + 生成待办 |
| 发布前 | `kb impact --base <last-release>` | 决定回归范围 |
| PR（有 script/oracle） | `kb run --changed --base <target>` | 真实失败（exit 1）即阻止合并 |
| 每日 | `kb run --suite smoke` | 告警；`error`(4) 不计入失败率 |

---

## 9. 版本与兼容

- 契约版本 `KB-CLI/1.0`；schema 顶层 `"const": "1.0"`。
- **只增不改**：新增错误码可以；改码含义、改信封字段名属于 breaking change，必须升大版本并在 `schema_version` 体现。
- 消费方（CI / 看板 / Agent）必须**忽略未知字段与未知码**，否则无法平滑升级。

## 10. 自测要求（实现方必须提供）

`tests/golden/` 至少覆盖：

1. 合法 spec → `exit 0`，`items` 为空
2. 每种 E 码各一个最小复现 → 精确匹配 `code` + `subject.id` + `pointer`
3. `--no-timestamp` 下两次运行输出**字节一致**
4. 源码改动 1 行 → 仅相关节点报 `E006`
5. `--strict` 下 W 码 → `exit 1`
6. 移除一个源码目录 → `exit 4` + `degraded_sources` 非空
7. `reconcile --write` 两次 → 第二次无变更（幂等）

参考实现见 `tests/validate_contract.py`（只覆盖 E001/E003/E004/E005/E011，用于示例自检，不是完整 `kb check`）。
