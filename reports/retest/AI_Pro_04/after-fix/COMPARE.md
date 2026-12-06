# S5 修复前后对比（抽取能力，不依赖人工判定）

| 指标 | 基线 | 修复后 | 结论 |
|---|---|---|---|
| api 端点抽取数 | 10/16 | **16/16** | ✅ |
| api 端点错误数（契约外） | 6 | **0** | ✅ |
| 前端调用抽取数 | 0/16 | **16/16** | ✅ |
| 状态迁移条数 | 0 | **5** | ✅ |
| 崩溃式 degraded | 1（node_modules） | **0** | ✅ |
| 无页面归属的调用 | 0（全丢） | 11/16（已记 degraded） | ✅ 可见 |
| 无页面归属的定位器 | 2（静默） | 2/2（已记 degraded） | ✅ 可见 |

## 状态迁移明细（LoanStatus）

| from | to | 说明 |
|---|---|---|
| `SUSPENDED` | `BORROWED` | 源状态由 getStatus() 守卫确定 |
| `*` | `RETURNED` | 源状态未在方法内出现，规则记为 * |
| `*` | `SUSPENDED` | 源状态未在方法内出现，规则记为 * |
| `*` | `ACTIVE` | 源状态未在方法内出现，规则记为 * |
| `*` | `BORROWED` | 源状态未在方法内出现，规则记为 * |

## 前端调用抽取明细

| method | url | 页面归属 |
|---|---|---|
| GET | `/books` | — |
| POST | `/books` | — |
| DELETE | `/books/{id}` | — |
| GET | `/books/{id}` | — |
| PUT | `/books/{id}` | — |
| GET | `/loans` | /loans |
| POST | `/loans` | /loans |
| POST | `/loans/{id}/renew` | /loans |
| POST | `/loans/{id}/return` | /loans |
| GET | `/members` | — |
| POST | `/members` | — |
| DELETE | `/members/{id}` | — |
| GET | `/members/{id}` | — |
| PUT | `/members/{id}` | — |
| GET | `/members/{id}/loans` | — |
| GET | `/stats/overview` | / |

## 其它 degraded（应可解释）
- LoanServiceTest#loan 的迁移 *->BORROWED 未找到调用它的接口，GUARDS 边将缺失
- LoanServiceTest#loan 的迁移 *->BORROWED 未找到调用它的接口，GUARDS 边将缺失
- LoanServiceTest#loan 的迁移 *->BORROWED 未找到调用它的接口，GUARDS 边将缺失
- LoanServiceTest#loan 的迁移 *->BORROWED 未找到调用它的接口，GUARDS 边将缺失
- LoanServiceTest#loan 的迁移 *->BORROWED 未找到调用它的接口，GUARDS 边将缺失
- 2 个定位器无法归属页面（BaseModal×1, ToastHost×1），LOCATES 边会缺失
- 11 个前端调用无法关联页面（CALLS 边会缺失），示例: frontend/src/api/books.js: GET /books
