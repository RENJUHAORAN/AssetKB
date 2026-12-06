# 证据快照说明

> 本目录是**复测与落地过程的证据**，不是源文件。源文件在仓库根（`schema/`、`kb/`、`docs/` 等）。

## 为什么放在仓库里

这些报告是判断"适配器到底准不准"的唯一依据。丢掉它们，`BEFORE-AFTER.md` 里的 0.94 就变成无法复核的口径。

## 目录

| 路径 | 内容 |
|---|---|
| `retest/AI_Pro_04/` | 真实仓复测（BookNest）：基线 / 修复 / 复测三轮样本与报告 |
| `retest/AI_Pro_04/baseline/` | **冻结**的修复前数据，复测时不得覆盖 |
| `retest/AI_Pro_04/after-fix/` | 第一轮修复（含回退，保留作证据） |
| `retest/AI_Pro_04/after-fix2/` | 终版复测 |
| `retest/AI_Pro_04/patches/` | 4 个可 `git apply` 的 testid 补丁 |
| `retest/AI_Pro_04/locator-gap*.csv` | 定位缺口清单（补丁前 / 补丁后） |
| `e2e/library/` | 端到端示例：`kb build/check` 在真实仓上的产物 |
| `D1-D2-LANDING.md` | D1（补丁落地）与 D2（门禁接入）的执行记录 |

## 注意

- 这些目录里的 `schema/`、`spec/` 是**各轮运行时的副本**，用于让报告可独立复现，不必和根目录保持一致。
- 报告里保留了 `F:\AI4TESTS\...` 这类绝对路径，是当时的真实输出，**未做改写**（改了就无法证明是实跑）。
- 判断"当前代码是什么状态"，请看根目录，不要看这里。

## 复现

```powershell
py -3 -m pytest -o addopts="" -q                    # 全部测试
py -3 tests/validate_contract.py                    # 契约自检
py -3 -m kb check --no-timestamp                    # 资产门禁
py -3 -m kb probe --frontend <前端目录> --out gap.csv  # 定位缺口
```

各轮复测的原始命令记录在对应 `REPORT.md` / `COMPARE.md` 顶部。
