# STATUS · 项目状态与缺口清单

> **这是本项目的唯一入口。** 想知道"做到哪了、还差什么、怎么接着做"，只看这一份。
> 更新日期：2026-12-06　对应 commit 见 `git log -1`
> 详细契约见 [`kb-cli-contract.md`](kb-cli-contract.md)，踩坑见 [`PITFALLS.md`](PITFALLS.md)。

---

## 1. 一页结论

**目标**：让「需求 → 用例 → 脚本 → 执行 → 判定 → 回馈」整条链路不断点。

**判断标准只有两条**（不满足这两条，其他都是演示）：

| 标准 | 状态 | 证据 |
|---|---|---|
| ① AI 产物进 CI 门禁 | ✅ **成立** | 修复前 `kb probe --max-p0 0` → exit 1；修复后 → exit 0 |
| ② 执行结果回流资产库 | ✅ **成立** | `RUN-*` 落 `spec/runs/`，`kb run --list/--diff` 可追溯 |

**完成度**：资产层 + 门禁 + 执行判定 + 需求摄入 + 脚本生成 + 缺陷归因 + 用例推导 + oracle 编写 + 视觉 oracle = 全链路已通（约 **95%**）。

**仍缺**（按优先级，详见 §3）：

```
G3 真实仓长跑     ← 只在 1 个真仓 + 夹具验证过
G6 多环境治理     ← 同一 case 无法多环境跑
G7 规模验证       ← 百级节点无压力，万级待验证（按需触发）
```

---

## 2. 已完成（按链路顺序，每条附实测证据）

| 环节 | 交付 | 实测证据 |
|---|---|---|
| **代码 → 业务模型** | spring 适配器：event / state / role / guard / DTO；状态迁移经**调用图回连事件**（GUARDS） | `tests/test_spring.py` 13 条 |
| **契约 → 接口资产** | openapi 适配器 + `$ref` 内联；25 操作 → 38 节点 | `tests/test_openapi.py` 5 条 |
| **前端 → 定位契约** | vue 适配器 + `kb probe`：47 候选 → 检测出 14 个真缺口 | `tests/test_probe.py` 9 条 |
| **资产 → 门禁** | `kb check`：E001~E012 + W101~W107，退出码 0/1/2/3/4 | `tests/test_check.py` 19 条 |
| **变更 → 影响面** | `kb impact`：git diff → 受影响节点 + 应测用例/历史缺陷 | `tests/test_reconcile.py` 6 条 |
| **用例 → 执行** | `kb run` 调 pytest + json-report，产 `RUN-*` 与 `RAN_AS` | `tests/test_runner.py` 43 条 |
| **执行 → 判定** | oracle 两类：`assert`（AST 白名单）+ `contract`（OpenAPI schema） | `test_oracle.py` 46 + `test_contract.py` 16 |
| **结果 → 回流** | `RUN-*` 落 `spec/runs/`，`--list` / `--diff` 可对比、可标 unstable | `test_runner.py::test_r5_*` |
| **变更 → 只跑相关** | `kb run --changed`：改什么测什么（工作区+提交并集，SCRIPT 回溯 CASE） | `test_runner.py::test_r4_*` |
| **资产 → 防腐** | `kb reconcile`：ORPHAN / UNLINKED，只标记不删除 | `tests/test_reconcile.py` |
| **前端 → 补标** | 4 个可 `git apply` 的 patch，14 个 testid，零删除 | `reports/retest/AI_Pro_04/patches/` |
| **文档 → 需求** | `kb build --docs`：解析 md/html/word → `doc_section` fact → REQ-* 节点 | `tests/test_doc.py` 8 条 |
| **用例 → 脚本** | `kb generate`：从 CASE+API 生成 pytest 脚本 + EXECUTES 边 | `tests/test_generate.py` 9 条 |
| **失败 → 缺陷** | `kb triage`：归因失败 → DEF-* 候选 + FAILED_IN/CAUSED_BY 边；`--confirm --write` 入库 | `tests/test_triage.py` 11 条 |
| **需求 → 用例** | `kb derive`：图结构驱动 11 种方法论（等价类/边界值/场景法/状态机/判定表/权限矩阵/异常路径/错误推测） | `tests/test_derive.py` 14 条 |
| **用例 → oracle** | `kb write-oracle`：自然语言→assert 表达式 + AST 白名单编译校验 | `tests/test_write_oracle.py` 11 条 |
| **视觉 oracle** | `kb/visual.py`：像素差异（Pillow）+ 结构 diff（DOM），不用大模型 | `tests/test_visual.py` 6 条 |

### 关键实测数字（不是估算）

```
真仓复测（AI_Pro_04，50 条人工对账）
  总体 precision      0.89  →  0.94
  api_route recall    0.62  →  1.00
  ui_call   recall    0.00  →  1.00
  7 项门槛            6 通过 / 1 未通过（state，见下）

全量测试              231 passed
契约自检              nodes=6 edges=5 problems=0
资产门禁              kb check exit 0
踩坑台账              34 条（带 file:line 证据）
CLI 命令             10 个（check/build/reconcile/probe/run/impact/generate/triage/derive/write-oracle）
```

> **state precision 0.83 不是缺陷**：代码里 `loan.setStatus()` 前没有 `getStatus()==X` 守卫，
> 规则正确地拒绝猜测源状态，记为 `*`。这是设计选择，不是 bug。

---

## 3. 缺口清单

按「影响 × 依赖 × 预估」排序。**每条都给了验收标准**，达标即可关闭。

### G1 · 需求摄入（文档适配器）✅ 已关闭

| 项 | 内容 |
|---|---|
| **影响** | `REQ-*` 只能人工录入，**需求 → 用例这一环还是断的** |
| **现状** | ✅ 已关闭：`kb/adapters/doc.py` 解析 md/html/word → `doc_section` fact → `kb build --docs` 生成 REQ-* 节点 |
| **预估** | 2~3 天 |
| **验收** | ✅ 达标：md 文档 → 生成 REQ-* 节点 → `kb check` exit 0；`tests/test_doc.py` 8 条 |
| **注意** | 需求文档常带图片/表格 → 需要多模态解析；文档与代码冲突时**以代码为准**，文档差异单列 |

### G2 · 缺陷归因 + 确认入库 ✅ 已关闭

| 项 | 内容 |
|---|---|
| **影响** | `RUN fail` → 缺陷单要人工搬运，**回馈闭环缺最后一环** |
| **现状** | ✅ 已关闭：`kb/triage.py` 归因失败 → DEF-* 候选 + FAILED_IN/CAUSED_BY 边；`kb triage --confirm --write` 入库 |
| **预估** | 2~3 天 |
| **验收** | ✅ 达标：kb run 失败 → kb triage 产出 DEF-* 候选 → 人工确认 → 入库；`tests/test_triage.py` 11 条 |
| **注意** | **不要自动创建缺陷单**——先产出候选，人工确认后再推。自动创建会产生大量噪音单 |

### G3 · 真实仓长跑验证

| 项 | 内容 |
|---|---|
| **影响** | 只在 **1 个真仓**（AI_Pro_04）+ 夹具仓验证，样本量小 |
| **现状** | 复测方法论（`tools/retest.py`）已就绪，可复用 |
| **预估** | 1~2 天 |
| **验收** | 在 **≥3 个真实仓**各跑满一周，`degraded` 全部可解释、无静默失败 |
| **注意** | 每接一个仓，按 `docs/extractor-contract.md §7` 抽样 50 条对账，报 precision ≥0.90 |

### G4 · 脚本生成（用例 → pytest 代码）✅ 已关闭

| 项 | 内容 |
|---|---|
| **影响** | 现在 `SCRIPT-*` 要人写，`EXECUTES` 边要人工连 |
| **现状** | ✅ 已关闭：`kb/generate.py` 从 CASE+API 生成 pytest 脚本 + EXECUTES 边；`kb generate --write` 入库 |
| **预估** | 3~5 天 |
| **验收** | ✅ 达标：给定 CASE + API → 生成 pytest 脚本（可 collect）+ SCRIPT 节点 + EXECUTES 边；`tests/test_generate.py` 9 条 |
| **注意** | 生成的脚本必须可重复生成（同样输入同样输出），否则会变成不可维护的一次性代码 |

### G5 · 视觉 oracle（O5）✅ 已关闭

| 项 | 内容 |
|---|---|
| **影响** | UI 断言只能靠 `testid` + DOM，布局类问题测不到 |
| **现状** | ✅ 已关闭：`kb/visual.py` 实现像素差异（Pillow）+ 结构 diff（DOM）；runner.py 加 visual kind 分支 |
| **预估** | 2~3 天 |
| **验收** | ✅ 达标：截图基线 + 像素阈值；`tests/test_visual.py` 6 条 |
| **注意** | 不要用大模型判断"看起来对不对"——不可复现。先做像素/结构阈值 |

### G6 · 多环境治理

| 项 | 内容 |
|---|---|
| **影响** | `ENV-*` 类型有，无实现；同一 case 无法在多环境跑 |
| **预估** | 2 天 |
| **验收** | 同一 `CASE-*` 在 2 个 `ENV-*` 都能跑，`RUN-*` 里能区分环境 |
| **注意** | 数据隔离（脱敏）必须一起做，否则会把生产数据带进测试环境 |

### G7 · 规模验证

| 项 | 内容 |
|---|---|
| **影响** | `spec/` 是文件事实源，无 DB / 向量索引 |
| **现状** | 当前规模（百级节点）无压力 |
| **预估** | 按需（触发条件：`kb check` 超过 10s） |
| **验收** | 1 万节点全量 `check` < 10s；5 万节点 < 45s |
| **注意** | 先加缓存与并发，**不要先降校验强度** |

---

## 4. 已知边界（不要指望工具做这些）

| 边界 | 说明 |
|---|---|
| 适配器是正则/符号表，**不是编译器级 AST** | 泛型、注解处理器、反射注册、字符串拼 URL 抽不到 → 写入 `degraded.notes`，不猜 |
| `state` 源状态只在有 `getStatus()` 守卫时确定 | 否则记 `*`。这是**设计选择**，不是 bug |
| `error` 与 `fail` 必须分开 | exit **4** vs **1**。混在一起会把"环境挂了"算成"产品有 bug" |
| `spec/` 是文件事实源 | 无 DB / 向量索引；规模大了再评估（G7） |
| 前端定位依赖 `data-testid` | 没有 testid 时 `kb probe` 会报缺口，不会假装成功 |
| 契约是**内部约定 v1.0** | 不兼容 SARIF / JUnit XML；要对接外部需写导出适配器 |

---

## 5. 内网继续开发指南

### 5.1 环境

```bash
# Python 3.10+
pip install -r requirements.txt
# pyyaml / jsonschema / pytest / pytest-json-report
```

> Windows 上 `python` 可能是 Microsoft Store 占位符，统一用 `py -3`。

### 5.2 第一天做什么（30 分钟）

```bash
py -3 -m pytest -o addopts="" --tb=no -q      # 期望 231 passed
py -3 tests/validate_contract.py              # 期望 problems=0
py -3 -m kb check --no-timestamp              # 期望 exit 0
py -3 -m kb --help                            # 6 个命令
```

然后**读 `docs/PITFALLS.md` 的 34 条**——能省掉你一半返工。

### 5.3 改代码前必读

| 要改什么 | 先读 |
|---|---|
| 命令行为 / 错误码 / 退出码 | `docs/kb-cli-contract.md`（**这是契约，不是文档**） |
| 加语言适配器 | `docs/extractor-contract.md` |
| 改前端定位规则 | `docs/TESTID-GUIDE.md` |

### 5.4 加新语言适配器（只做一件事）

```
只实现 kb/adapters/<lang>.py：产出 facts（符合 schema/facts.schema.json）
不要碰 synth / validate / write —— facts IR 已经把语言隔离了
```

验收：`tests/golden/<lang>-mini/` 夹具 + precision ≥0.90 / recall ≥0.75。

### 5.5 AI 接手提示词模板（可直接复制）

```text
你在 AssetKB（资产层测试知识库）仓库工作。

先读这三份，不要跳过：
1. docs/STATUS.md        —— 现在到哪、还差什么
2. docs/PITFALLS.md      —— 34 个已踩过的坑
3. docs/kb-cli-contract.md —— 命令契约（错误码/退出码不可随意改）

硬约束（违反即破坏契约）：
- 不改 E001~E012 / W101~W107 的码含义
- 不改退出码语义：0 通过 / 1 fail / 2 用法 / 3 内部 / 4 error
- oracle 表达式必须走 AST 白名单，禁止 eval；编译失败阻断，绝不兜底通过
- error 不得计入失败率
- RUN-* 只写 spec/runs/，绝不改 spec/nodes/

每次改动后必须实跑：
  py -3 -m pytest -o addopts="" --tb=no -q
  py -3 tests/validate_contract.py
  py -3 -m kb check --no-timestamp

做完请报：实际命令输出（不要复述旧数字）+ 与预期的偏差。
```

### 5.6 目录导航

```
kb/            CLI 实现
├─ oracle.py   O1 断言：AST 白名单 + JSONPath + 四态
├─ contract.py O2 契约：OpenAPI schema 校验
├─ runner.py   选→跑→判；RUN-* 落盘与历史
├─ probe.py    前端定位缺口探针
└─ adapters/   openapi / spring / vue / traffic

schema/        契约：node / edge / facts / report + registry（语义层）
spec/          事实源（入库、可评审、可回滚）
docs/          文档（见 §6）
tests/         213 条测试
reports/       真仓复测证据与补丁（快照，非源文件）
```

---

## 6. 文档地图

| 找什么 | 看哪份 |
|---|---|
| **现在到哪了 / 还差什么** | **本文 `STATUS.md`（唯一入口）** |
| 命令怎么用、错误码、退出码 | `docs/kb-cli-contract.md` |
| 加适配器、语言能力矩阵 | `docs/extractor-contract.md` |
| 踩过的 34 个坑 | `docs/PITFALLS.md` |
| 前端 data-testid 规范与门禁 | `docs/TESTID-GUIDE.md` |
| 里程碑、与计划的偏差 | `docs/IMPLEMENTATION.md` |
| 一页纸交接（历史视角） | `docs/HANDOVER.md` |
| 真仓复测原始数据 | `reports/retest/AI_Pro_04/` |

---

## 7. 更新约定

- **改了代码就改这里**：§2 的数字、§3 的缺口状态，必须同步
- **关缺口**：在 §3 对应行标注 `✅ 已关闭（commit xxx）`，不要删行（保留历史）
- **加新缺口**：按 `G<N>` 顺延，必须带**验收标准**，否则无法关闭
- **文档漂移有守卫**：`tests/test_docs_consistency.py` 会校验本文的数字与实际一致
