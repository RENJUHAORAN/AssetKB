# AssetKB · 资产层测试知识库

把「代码 / 契约 / 流量」变成**带证据、可 diff、可门禁**的测试资产库。
契约驱动：OpenAPI / Java / Vue / HAR → facts → spec → 门禁。

```
OpenAPI / Java / Vue / HAR ──adapter──> facts.json ──synth──> spec/*.yaml ──check──> CI
```

## 快速开始

```powershell
py -3 -m pip install -r requirements.txt

# 1) 校验现有资产（示例仓应为 exit 0）
py -3 -m kb check --no-timestamp

# 2) 从 OpenAPI 生成一整域资产
py -3 -m kb build --domain order --openapi apis/order.openapi.yaml --write

# 3) 对账 / 影响面
py -3 -m kb reconcile --no-timestamp
py -3 -m kb impact --base origin/main

# 4) 前端定位契约缺口（data-testid 补标清单）
py -3 -m kb probe --frontend ./frontend/src --out locator-gap.csv

# 5) 执行 + 判定（接口域，需要 spec 里有 SCRIPT 与 ORAC）
py -3 -m kb run --case CASE-ORDER-APPROVE-MAIN --contract apis/order.openapi.yaml
py -3 -m kb run --changed --base origin/main
py -3 -m kb run --list

# 6) 从需求文档生成 REQ 资产（md/html/word）
py -3 -m kb build --domain order --docs specs/requirements/*.md --write

# 7) 从用例+接口生成 pytest 脚本
py -3 -m kb generate --case CASE-ORDER-APPROVE-MAIN --write

# 8) 执行失败后归因缺陷
py -3 -m kb triage --run-file reports/run.json --out reports/triage.json
py -3 -m kb triage --confirm reports/triage.json --write

# 9) 从需求推导测试用例（11 种方法论）
py -3 -m kb derive --from REQ-ORDER-APPROVE --write

# 10) 从用例 expected 生成 assert oracle
py -3 -m kb write-oracle --case CASE-ORDER-APPROVE-MAIN --write
```

> Windows 上 `python` 可能是 Microsoft Store 占位符，统一用 `py -3`。

## 命令

| 命令 | 作用 | 退出码 |
|---|---|---|
| `kb build` | 适配器抽取 → 合成 → 落盘 spec（默认 dry-run） | 0 / 1（`--check` 有差异） |
| `kb check` | 结构与语义门禁：E001~E011 + W101~W107 | 0 / 1 / 2 / 3 / 4（降级） |
| `kb reconcile` | 对账：ORPHAN / UNLINKED；`--write` 只标记不删除 | 0 / 1（`--fail-on`） |
| `kb impact` | git diff → 受影响节点 + 应测用例/缺陷 | 0 |
| `kb probe` | 前端定位缺口清单（P0/P1/P2 + 建议 testid）；`--max-p0 N` 可当门禁 | 0 / 1（超限） |
| `kb run` | 选→跑→判：调 pytest + oracle（assert/contract），产 RUN-* | 0 / 1 fail / 2 / 3 / **4 error** |
| `kb run --list/--diff` | 运行历史与前后对比（只读，不执行） | 0 |
| `kb generate` | 从 CASE+API 生成 pytest 脚本 + EXECUTES 边（模板驱动，可重复生成） | 0 / 2 |
| `kb triage` | kb run 失败后归因：产出 DEF-* 候选 + FAILED_IN/CAUSED_BY 边建议；`--confirm --write` 入库 | 0 |
| `kb derive` | 从 REQ 推导测试用例（图结构驱动 11 种方法论） | 0 / 2 |
| `kb write-oracle` | 从 CASE expected 生成 assert oracle（规则映射 + AST 编译校验） | 0 / 2 |

## 目录

```
schema/          契约：node/edge/facts/report schema + registry（语义）
docs/            文档索引（见下方「文档地图」）
kb/              实现：loader / validate / synth / write / reconcile / probe / adapters
spec/            事实源（入库、可评审、可回滚）
overrides/       人工校准（叠加，不覆盖原始抽取）
tests/           golden 仓 + 负例 + 单测 + 文档一致性守卫
```

## 文档地图

| 文档 | 内容 |
|---|---|
| `docs/STATUS.md` | **先读这个**：已完成 / 缺口清单 G1~G7 / 内网继续开发指南 |
| `docs/HANDOVER.md` | 历史视角的交接说明（最新状态以 STATUS.md 为准） |
| `docs/PITFALLS.md` | 踩坑台账（32 条），带 file:line 证据与"是否计入适配器精度"判定 |
| `docs/kb-cli-contract.md` | CLI 契约：错误码、退出码、判定口径、CI 接入 |
| `docs/extractor-contract.md` | 适配器契约 + 语言/框架能力矩阵 + 各语言坑位 |
| `docs/TESTID-GUIDE.md` | 前端定位规范：查询优先级、命名、枚举派生规则、门禁 |
| `docs/IMPLEMENTATION.md` | 里程碑状态、与计划的偏差、已知边界 |
| `reports/retest/AI_Pro_04/` | 真仓复测：基线 / 报告 / 前后对比 / 补丁 |

## 验证

```powershell
py -3 -m pytest -q
py -3 tests/validate_contract.py
```

实现状态与偏差记录见 `docs/IMPLEMENTATION.md`；
文档数字由 `tests/test_docs_consistency.py` 守卫，改代码不改文档会导致测试红。
