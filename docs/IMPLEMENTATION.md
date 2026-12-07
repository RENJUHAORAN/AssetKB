# 实现状态与偏差记录

契约：`docs/kb-cli-contract.md`（CLI）、`docs/extractor-contract.md`（适配器）、`schema/*`。

## 里程碑状态

| 里程碑 | 状态 | 实际产出 |
|---|---|---|
| M0 工程骨架 | ✅ | `pyproject.toml`、`kb` 包、`py -3 -m kb` 零安装可运行 |
| M1 校验内核 | ✅ | `loader` / `registry` / `validate` / `policy` / `report`；E001~E011 + W101/W102/W103/W106/W107 |
| M2 合成器 | ✅ | `synth` 7 条规则、`write` 稳定序列化 + 幂等 + 版本递增 |
| M3 OpenAPI 适配器 | ✅ | 20 路径 / 25 操作 → 38 节点 / 13 边，`check` exit 0，重跑 0 变更 |
| M4 Spring 适配器 | ✅ | 类级+方法级路径拼接、`@PreAuthorize`、枚举迁移、DTO 字段、**迁移经调用图回连事件（GUARDS）** |
| M5 Vue 适配器 | ✅ | vue-router 路由、testid/aria 定位器、axios 调用归一化 + CALLS |
| M6 reconcile / impact / CI | ✅ | ORPHAN/UNLINKED、安全写回、影响面、GitHub/GitLab/pre-commit |
| M7 traffic(HAR) | ✅（最小） | HAR → `traffic_sample`，含路径归一化 |
| S5 适配器修复 | ✅ | 修 5 个缺陷（PF-010/011/012/013/014），真仓复测 api/ui_call recall 转 1.00 |
| 前端定位治理 | ✅ | `kb probe` + `docs/TESTID-GUIDE.md` + `locator-gap.csv`（14 缺口）+ 4 个可 apply 补丁 |
| R1 oracle 编译器 | ✅ | AST 白名单 + JSONPath + 四态判定；5 条注入实测返回 error 而非 pass |
| R2 runner | ✅ | `kb run` 调 pytest + json-report，产 RUN-* 与 RAN_AS；e2e 覆盖 pass/fail/退出码 |
| R3 退出码 | ✅ | 0 pass/skip、1 fail、2 用法、3 内部、4 error；四态聚合 error > fail > pass > skip |
| R4 --changed | ✅ | 改什么测什么：工作区+提交并集、SCRIPT 回溯 CASE |
| R5 运行历史 | ✅ | `kb run --list/--diff`，追加合并不覆盖，可标 unstable |
| R6 contract oracle | ✅ | O2 契约校验：$ref 内联、枚举/必填/嵌套、四态、三段式 |
| R7 收尾 | ✅ | CLI 契约补 §7.5 kb run、CI 模板、台账 PF-020 关闭；新增 STATUS.md |
| M8 文档适配器（G1） | ✅ | `kb/adapters/doc.py`：解析 md/html/word → `doc_section` fact → `kb build --docs` 生成 REQ-*；`tests/test_doc.py` 8 条 |
| M9 脚本生成（G4） | ✅ | `kb/generate.py`：从 CASE+API 生成 pytest 脚本 + EXECUTES 边；`kb generate --write`；`tests/test_generate.py` 9 条 |
| M10 缺陷归因（G2） | ✅ | `kb/triage.py`：归因失败 → DEF-* 候选 + FAILED_IN/CAUSED_BY 边；`kb triage --confirm --write` 入库；`tests/test_triage.py` 11 条 |
| M11 用例推导 | ✅ | `kb/derive.py`：图结构驱动 11 种方法论（等价类/边界值/场景法/状态机/判定表/权限矩阵/异常路径/错误推测）；`kb derive --from REQ-* --write`；`tests/test_derive.py` 14 条 |
| M12 Oracle 编写 | ✅ | `kb/write_oracle.py`：自然语言→assert 表达式 + AST 白名单编译校验；`kb write-oracle --case` --write`；`tests/test_write_oracle.py` 11 条 |
| M13 视觉 oracle（G5） | ✅（最小） | `kb/visual.py`：像素差异（Pillow）+ 结构 diff（DOM）；runner.py 加 visual kind 分支；`tests/test_visual.py` 6 条 |

验证：`py -3 -m pytest -o addopts="" --tb=no -q` → **231 passed**（含 oracle 46、runner 43、contract 16、probe 9、doc 8、generate 9、triage 11、derive 14、write-oracle 11、visual 6、文档守卫 12、CI 守卫 8）。

## ① 状态迁移回连事件（已完成）

`OrderService.approve` 的 `if (getStatus() == PENDING) { setStatus(APPROVED); }`
现在会经调用图回连到 `OrderController#approve`，产出：

```
GUARDS  ST-ORDER-ORDERSTATUS -> EV-ORDER-POST-API-ORDERS-ID-APPROVE
        assert: state == PENDING
        evidence: OrderService.java:24 + OrderController.java:22
```

实测：Spring golden 仓产出 `GUARDS` 2 条；改 `OrderService.java` 后 `impact --depth 2`
受影响节点从 1 个（仅 state）变为 6 个（2 api + 2 event + role + state）。

回连规则（不猜）：调用图命中 → `high`；仅同名方法兜底 → `medium`；
两者皆无 → 写 `degraded.notes`，不建边。

实测三个分支（同一份契约分别跑）：

| 场景 | GUARDS | 边的 confidence | build 退出码 |
|---|---|---|---|
| Controller → `orderService.approve()`（调用图命中） | 2 | `high` | 0 |
| 字段类型不可解析，但方法同名 `approve` | 1 | `medium` | 0 |
| 方法名不同且无调用关系（`settle` / `approveOrder`） | 0 | — | 4（degraded，带 note） |

## 与计划的偏差（均已同步进契约文档）

| # | 偏差 | 原因 | 影响 |
|---|---|---|---|
| 1 | 包目录用 `kb/` 而非 `src/kb/` | `src/` 布局下 `py -3 -m kb` 需要先安装；扁平布局零安装即可跑，符合"一天内见结果" | 无 |
| 2 | 负例夹具改为 `tests/fixtures/cases.py` 数据驱动，而非 `fixtures/bad/` 目录树 | 每个码一个临时仓，避免 13 份重复 YAML 腐烂 | 覆盖等价，仍是"每码一例" |
| 3 | `E002` 只对强证据型节点生效 | 原规则会让"人工确认的用例"永远无法是 high，与实务冲突 | 规则写进 `registry.evidence_rules.strong_required_types` |
| 4 | ID 末尾允许 `-NN` | 定位器等资产需要同名不同实例，否则只能靠无意义前缀区分 | 同步 `node/edge.schema.json` + `registry.id_rules` |
| 5 | `reconcile --write` 不改写 `STALE` 的 `content_hash` | 改写会掩盖漂移，`E006` 将永不触发 | 契约 §5.4 已改写；`STALE` 转 `review` |
| 6 | `reconcile` 默认不因阈值阻断 | 对账是体检，不该把流水线变红 | `policy.reconcile.fail_on_threshold: false` |
| 7 | 合成边规则：3 条声明式 join 在 `registry.synthesis`，其余 4 条在 `synth.py` | 事件/角色/覆盖规则需要额外语义，硬塞进 YAML 会变成伪 DSL | 4 条代码规则均有单测 |

## 契约文件的两处修正

| 文件 | 修正 | 理由 |
|---|---|---|
| `schema/report.schema.json` | `items[].code` 增加 `AFFECTED` | `kb impact` 需要它，原 pattern 缺失 |
| `schema/{node,edge}.schema.json`、`registry.yaml` | ID 正则增加可选 `-NN` 段 | 与 `id_rules` 描述的 `[-NN]` 对齐 |

## 已知边界

> 当前状态与缺口清单见 `docs/STATUS.md`。
> 已知问题、根因与处置口径统一记录在 `docs/PITFALLS.md`（**34 条**，带 file:line 证据与“是否计入适配器精度”判定）。

- 适配器是正则/符号表实现，**不是编译器级 AST**：泛型、注解处理器、反射注册、字符串拼 URL 覆盖不到，缺口写入 `degraded.notes`。
- `E010` 仅在存在 `DOM-*` 节点（域已登记）时启用；否则不阻断，避免空配置误杀。
- `check --changed-only` 依赖 `git`；非 git 环境请跑全量。
- 尚无数据库/向量索引：`spec/` + `spec/index.json` 即事实源（计划内）。

## 复现命令

```powershell
py -3 -m pytest -o addopts="" -q
py -3 tests/validate_contract.py
py -3 -m kb check --no-timestamp
py -3 -m kb probe --frontend <前端源码目录> --out locator-gap.csv
```

交接基线（含实跑输出）见 `docs/HANDOVER.md`；文档数字由 `tests/test_docs_consistency.py` 守卫。
