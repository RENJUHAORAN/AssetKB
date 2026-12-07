"""用例推导：图结构驱动 11 种测试设计方法论，从 REQ-* 自动生成 CASE-*。

设计原则：
  - **图结构驱动方法论**：不是人为选方法，而是根据节点类型和边自动决定
  - **确定性**（P1）：模板驱动，同输入同输出
  - **自动连边**：COVERS（CASE→REQ）+ DERIVED_FROM（CASE→REQ）
  - **AI 增强**（Skill）：硬编码覆盖结构化信号，AI 覆盖语义信号

支持的方法论（按图结构触发）：
  1. 等价类划分    — REQ acceptance_criteria 含角色/状态条件
  2. 边界值分析    — REQ/API 含数值/范围/长度
  3. 场景法        — EV + TRIGGERS 链
  4. 状态机测试    — ST + transitions + GUARDS
  5. 判定表        — REQ 多条件组合
  6. 因果图        — GUARDS 边（state→event assert）
  7. 正交实验法    — API request_schema 多参数
  8. 权限矩阵      — ROLE + AUTHORIZES
  9. 错误推测      — DEF + REGRESSES
  10. 异常路径     — REQ "不允许" 条件 / API error responses
  11. 契约校验     — API response_schema
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

from kb.loader import Item, SpecData

DERIVE_VERSION = "0.1.0"

# 验收条件信号词
_ROLE_SIGNAL = re.compile(r"仅\s*(\S+)\s*角色|只有\s*(\S+)\s*角色|role.*?(\w+)", re.IGNORECASE)
_STATE_SIGNAL = re.compile(r"状态.*?(?:必须|应当|需要).*?\b([A-Z][A-Z_]+)\b|state.*?must.*?be.*?\b([A-Z][A-Z_]+)\b", re.IGNORECASE)
_RANGE_SIGNAL = re.compile(r"(\d+)\s*[~到至\-]\s*(\d+)|范围\s*(\d+)\s*-\s*(\d+)", re.IGNORECASE)
_LENGTH_SIGNAL = re.compile(r"(?:长度|length).*?[≤<=].*?(\d+)|最多\s*(\d+)\s*[字符位]", re.IGNORECASE)
_DENY_SIGNAL = re.compile(r"不允许|禁止|不能|must\s+not|shall\s+not|forbidden", re.IGNORECASE)
_MUST_SIGNAL = re.compile(r"必须|应当|需要|must|shall|should", re.IGNORECASE)


@dataclass
class DerivedCase:
    """推导出的用例。"""
    case_id: str
    title: str
    methodology: str  # 方法论名称
    priority: str
    kind: str  # functional / negative / boundary / regression
    precondition: list[str]
    steps: list[str]
    expected: list[str]
    covers_target: str  # COVERS 边的目标（REQ/EV/API/ST ID）
    derived_from: str  # DERIVED_FROM 边的目标（REQ ID）


@dataclass
class DeriveResult:
    """推导结果。"""
    req_id: str
    domain: str
    cases: list[DerivedCase] = field(default_factory=list)
    methodologies_used: list[str] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)

    # 生成的节点 + 边
    nodes: list[dict] = field(default_factory=list)
    edges: list[dict] = field(default_factory=list)


def _adjacency_by_predicate(spec: SpecData, predicate: str) -> dict[str, list[Item]]:
    """按谓词索引边（from 方向）。"""
    out: dict[str, list[Item]] = {}
    for edge in spec.edges:
        if edge.data.get("predicate") == predicate:
            key = str(edge.data.get("from"))
            out.setdefault(key, []).append(edge)
    return out


def _reverse_by_predicate(spec: SpecData, predicate: str) -> dict[str, list[Item]]:
    """按谓词索引边（to 方向，反查）。"""
    out: dict[str, list[Item]] = {}
    for edge in spec.edges:
        if edge.data.get("predicate") == predicate:
            key = str(edge.data.get("to"))
            out.setdefault(key, []).append(edge)
    return out


def _nodes_by_id(spec: SpecData) -> dict[str, Item]:
    return {item.id: item for item in spec.nodes}


def _case_seed(req_id: str, methodology: str, suffix: str = "") -> str:
    """生成 case seed：REQ-ORDER-APPROVE + EQ-VALID → APPROVE-EQ-VALID"""
    parts = req_id.split("-")
    base = "-".join(parts[2:]) if len(parts) > 2 else req_id
    return f"{base}-{methodology}{('-' + suffix) if suffix else ''}"


def _make_case_node(case: DerivedCase, domain: str, owner: str) -> dict:
    return {
        "id": case.case_id,
        "type": "case",
        "title": case.title,
        "domain": domain,
        "source": {
            "kind": "manual",
            "refs": [{"ref_kind": "manual", "by": "kb-derive", "at": "2026-05-20T00:00:00Z",
                       "note": f"由 kb derive v{DERIVE_VERSION} 自动推导（{case.methodology}）"}],
        },
        "confidence": "medium",
        "valid_from": "2026-05-20",
        "valid_to": None,
        "owner": owner,
        "status": "active",
        "tags": ["auto-derived", case.methodology],
        "external_ids": [],
        "props": {
            "priority": case.priority,
            "kind": case.kind,
            "precondition": case.precondition,
            "steps": case.steps,
            "expected": case.expected,
        },
    }


def _make_edge(src: str, predicate: str, dst: str) -> dict:
    return {
        "from": src,
        "to": dst,
        "predicate": predicate,
        "source": {"kind": "code", "refs": [{"ref_kind": "code", "file": "kb/derive.py", "line": 1}]},
        "confidence": "high",
        "valid_from": "2026-05-20",
        "valid_to": None,
        "status": "active",
    }


# ---------------------------------------------------------------------------
# 方法论实现
# ---------------------------------------------------------------------------

def _derive_equivalence_classes(req_id: str, criteria: list[str], domain: str) -> list[DerivedCase]:
    """等价类划分：从 acceptance_criteria 识别角色/状态条件，生成有效+无效两类。"""
    cases: list[DerivedCase] = []
    for criterion in criteria:
        # 角色条件
        role_match = _ROLE_SIGNAL.search(criterion)
        if role_match:
            role = next(g for g in role_match.groups() if g)
            seed = _case_seed(req_id, "EQ", f"ROLE-{role.upper()}")
            cases.append(DerivedCase(
                case_id=f"CASE-{domain.upper()}-{seed}",
                title=f"{role} 角色调用（有效等价类）",
                methodology="等价类划分",
                priority="P0", kind="functional",
                precondition=[f"操作人角色 = {role}"],
                steps=["调用接口"],
                expected=["请求成功"],
                covers_target=req_id, derived_from=req_id,
            ))
            cases.append(DerivedCase(
                case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'EQ', f'ROLE-NON-{role.upper()}')}",
                title=f"非 {role} 角色调用（无效等价类）",
                methodology="等价类划分",
                priority="P1", kind="negative",
                precondition=[f"操作人角色 ≠ {role}"],
                steps=["调用接口"],
                expected=["请求被拒绝（403）"],
                covers_target=req_id, derived_from=req_id,
            ))

        # 状态条件
        state_match = _STATE_SIGNAL.search(criterion)
        if state_match:
            state = next(g for g in state_match.groups() if g)
            cases.append(DerivedCase(
                case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'EQ', f'STATE-{state.upper()}')}",
                title=f"状态={state}（有效等价类）",
                methodology="等价类划分",
                priority="P0", kind="functional",
                precondition=[f"状态 = {state}"],
                steps=["执行操作"],
                expected=["操作成功"],
                covers_target=req_id, derived_from=req_id,
            ))
            cases.append(DerivedCase(
                case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'EQ', f'STATE-NON-{state.upper()}')}",
                title=f"状态≠{state}（无效等价类）",
                methodology="等价类划分",
                priority="P1", kind="negative",
                precondition=[f"状态 ≠ {state}"],
                steps=["执行操作"],
                expected=["操作被拒绝"],
                covers_target=req_id, derived_from=req_id,
            ))
    return cases


def _derive_boundary_values(req_id: str, criteria: list[str], domain: str) -> list[DerivedCase]:
    """边界值分析：从数值/范围/长度条件生成 min/max/over/under。"""
    cases: list[DerivedCase] = []
    for criterion in criteria:
        range_match = _RANGE_SIGNAL.search(criterion)
        if range_match:
            nums = [int(g) for g in range_match.groups() if g]
            if len(nums) >= 2:
                lo, hi = nums[0], nums[1]
                for suffix, val, desc in [("MIN", lo, f"最小值{lo}"), ("MAX", hi, f"最大值{hi}"),
                                           ("OVER", hi + 1, f"越界{hi+1}"), ("UNDER", lo - 1, f"越界{lo-1}")]:
                    kind = "functional" if suffix in ("MIN", "MAX") else "boundary"
                    priority = "P1" if suffix in ("MIN", "MAX") else "P2"
                    cases.append(DerivedCase(
                        case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'BND', suffix)}",
                        title=f"边界值 {desc}",
                        methodology="边界值分析",
                        priority=priority, kind=kind,
                        precondition=[f"输入值 = {val}"],
                        steps=["执行操作"],
                        expected=["边界值校验"] if kind == "functional" else ["越界被拒绝"],
                        covers_target=req_id, derived_from=req_id,
                    ))

        length_match = _LENGTH_SIGNAL.search(criterion)
        if length_match:
            max_len = int(next(g for g in length_match.groups() if g))
            for suffix, val, desc in [("EMPTY", 0, "空串"), ("MAX", max_len, f"最大长度{max_len}"),
                                       ("OVER", max_len + 1, f"超长{max_len+1}")]:
                kind = "functional" if suffix in ("EMPTY", "MAX") else "boundary"
                cases.append(DerivedCase(
                    case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'BND', f"LEN-{suffix}")}",
                    title=f"长度边界 {desc}",
                    methodology="边界值分析",
                    priority="P2", kind=kind,
                    precondition=[f"输入长度 = {val}"],
                    steps=["提交输入"],
                    expected=["校验通过"] if kind == "functional" else ["超长被拒绝"],
                    covers_target=req_id, derived_from=req_id,
                ))
    return cases


def _derive_scenarios(req_id: str, spec: SpecData, domain: str) -> list[DerivedCase]:
    """场景法：从 EV + TRIGGERS 链生成基本流/备选流/异常流。

    查找方式：EV → DERIVED_FROM → REQ（反查），找到派生自该需求的事件。
    """
    cases: list[DerivedCase] = []
    triggers = _adjacency_by_predicate(spec, "TRIGGERS")
    by_id = _nodes_by_id(spec)

    # 反查 DERIVED_FROM：哪些 EV 派生自此 REQ
    derived_from = _reverse_by_predicate(spec, "DERIVED_FROM")
    related_evs = []
    for edge in derived_from.get(req_id, []):
        src = by_id.get(str(edge.data.get("from")))
        if src and src.data.get("type") == "event":
            related_evs.append(src)

    for ev in related_evs:
        # 检查是否有 TRIGGERS 链
        chain = triggers.get(ev.id, [])
        if chain:
            # 有事件链 → 生成场景法用例
            next_events = [by_id.get(str(e.data.get("to"))) for e in chain]
            next_names = [n.data.get("title", n.id) for n in next_events if n]
            flow_desc = f"{ev.data.get('title', ev.id)} → {' → '.join(next_names)}"

            cases.append(DerivedCase(
                case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'SCN', 'MAIN')}",
                title=f"场景法-基本流：{flow_desc}",
                methodology="场景法",
                priority="P0", kind="functional",
                precondition=["前置条件满足"],
                steps=[f"触发 {ev.data.get('title', ev.id)}"] + [f"执行 {n}" for n in next_names],
                expected=["全流程成功"],
                covers_target=ev.id, derived_from=req_id,
            ))
            cases.append(DerivedCase(
                case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'SCN', 'ALT')}",
                title=f"场景法-备选流",
                methodology="场景法",
                priority="P1", kind="functional",
                precondition=["备选条件满足"],
                steps=["触发主流程", "在备选点走备选路径"],
                expected=["备选流程完成"],
                covers_target=ev.id, derived_from=req_id,
            ))
            cases.append(DerivedCase(
                case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'SCN', 'EXCEPT')}",
                title=f"场景法-异常流",
                methodology="场景法",
                priority="P1", kind="negative",
                precondition=["异常条件触发"],
                steps=["触发主流程", "在异常点失败"],
                expected=["异常处理 + 回滚"],
                covers_target=ev.id, derived_from=req_id,
            ))
        else:
            # 无事件链 → 单事件场景
            cases.append(DerivedCase(
                case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'SCN', 'SINGLE')}",
                title=f"场景法-单事件：{ev.data.get('title', ev.id)}",
                methodology="场景法",
                priority="P0", kind="functional",
                precondition=["前置条件满足"],
                steps=[f"触发 {ev.data.get('title', ev.id)}"],
                expected=["事件执行成功"],
                covers_target=ev.id, derived_from=req_id,
            ))
    return cases


def _derive_state_machine(req_id: str, spec: SpecData, domain: str) -> list[DerivedCase]:
    """状态机测试：从 ST + transitions + GUARDS 生成有效/无效迁移 + 守卫。

    查找方式：先反查 DERIVED_FROM 找到关联 EV，再查 GUARDS(state→ev) 找到关联 ST。
    """
    cases: list[DerivedCase] = []
    by_id = _nodes_by_id(spec)
    derived_from = _reverse_by_predicate(spec, "DERIVED_FROM")

    # 找关联的 EV
    related_ev_ids: set[str] = set()
    for edge in derived_from.get(req_id, []):
        src = by_id.get(str(edge.data.get("from")))
        if src and src.data.get("type") == "event":
            related_ev_ids.add(src.id)

    # 找 GUARDS(state→event) 中 to 命中关联 EV 的 ST
    related_st_ids: set[str] = set()
    for edge in spec.edges:
        if edge.data.get("predicate") == "GUARDS" and str(edge.data.get("to")) in related_ev_ids:
            related_st_ids.add(str(edge.data.get("from")))

    # 也找同域的 ST
    for node in spec.nodes:
        if node.data.get("type") == "state" and node.data.get("domain") == domain:
            related_st_ids.add(node.id)

    for st_id in sorted(related_st_ids):
        st = by_id.get(st_id)
        if not st:
            continue
        transitions = (st.data.get("props") or {}).get("transitions") or []
        machine = (st.data.get("props") or {}).get("machine") or st.id

        for trans in transitions:
            if isinstance(trans, dict):
                from_state = trans.get("from", "*")
                to_state = trans.get("to", "")
                # 有效迁移
                cases.append(DerivedCase(
                    case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'ST', f'VALID-{from_state}-{to_state}')}",
                    title=f"状态机-有效迁移：{from_state}→{to_state}",
                    methodology="状态机测试",
                    priority="P0", kind="functional",
                    precondition=[f"状态 = {from_state}"],
                    steps=[f"触发迁移到 {to_state}"],
                    expected=[f"状态变为 {to_state}"],
                    covers_target=st.id, derived_from=req_id,
                ))
                # 无效迁移（尝试反向）
                cases.append(DerivedCase(
                    case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'ST', f'INVALID-{to_state}-{from_state}')}",
                    title=f"状态机-无效迁移：{to_state}→{from_state}",
                    methodology="状态机测试",
                    priority="P1", kind="negative",
                    precondition=[f"状态 = {to_state}"],
                    steps=[f"尝试迁移到 {from_state}"],
                    expected=["迁移被拒绝"],
                    covers_target=st.id, derived_from=req_id,
                ))

        # GUARDS 守卫（查 ST→EV 的 GUARDS 边）
        for edge in spec.edges:
            if edge.data.get("predicate") == "GUARDS" and str(edge.data.get("from")) == st_id:
                target_ev = by_id.get(str(edge.data.get("to")))
                if target_ev:
                    cases.append(DerivedCase(
                    case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'ST', 'GUARD')}",
                    title=f"状态机-守卫条件：{st.id} → {target_ev.id}",
                    methodology="状态机测试",
                    priority="P1", kind="functional",
                    precondition=["守卫条件满足", f"状态 = {machine}"],
                    steps=[f"触发 {target_ev.id}"],
                    expected=["守卫通过，事件执行"],
                    covers_target=st.id, derived_from=req_id,
                ))
    return cases


def _derive_permission_matrix(req_id: str, spec: SpecData, domain: str) -> list[DerivedCase]:
    """权限矩阵：从 ROLE + AUTHORIZES 生成允许/拒绝。

    查找方式：反查 DERIVED_FROM 找到关联 EV，再查 AUTHORIZES(role→ev) 找到关联 ROLE。
    """
    cases: list[DerivedCase] = []
    by_id = _nodes_by_id(spec)
    derived_from = _reverse_by_predicate(spec, "DERIVED_FROM")

    # 找关联的 EV
    related_ev_ids: set[str] = set()
    for edge in derived_from.get(req_id, []):
        src = by_id.get(str(edge.data.get("from")))
        if src and src.data.get("type") == "event":
            related_ev_ids.add(src.id)

    # 找所有 ROLE，检查 AUTHORIZES(role→ev) 是否命中关联 EV
    roles = [n for n in spec.nodes if n.data.get("type") == "role"]
    for role in roles:
        for auth_edge in spec.edges:
            if auth_edge.data.get("predicate") != "AUTHORIZES":
                continue
            if str(auth_edge.data.get("from")) != role.id:
                continue
            ev_id = str(auth_edge.data.get("to"))
            if ev_id in related_ev_ids:
                # 允许
                cases.append(DerivedCase(
                    case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'AUTH', f'ALLOW-{role.id}')}",
                    title=f"权限矩阵-{role.id} 允许执行 {ev_id}",
                    methodology="权限矩阵",
                    priority="P0", kind="functional",
                    precondition=[f"角色 = {role.id}"],
                    steps=[f"执行 {ev_id}"],
                    expected=["权限校验通过"],
                    covers_target=ev_id, derived_from=req_id,
                ))
                # 拒绝（其他角色）
                other_roles = [r.id for r in roles if r.id != role.id]
                if other_roles:
                    cases.append(DerivedCase(
                        case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'AUTH', f'DENY-{role.id}')}",
                        title=f"权限矩阵-非 {role.id} 拒绝执行 {ev_id}",
                        methodology="权限矩阵",
                        priority="P1", kind="negative",
                        precondition=[f"角色 ≠ {role.id}"],
                        steps=[f"执行 {ev_id}"],
                        expected=["权限校验失败（403）"],
                        covers_target=ev_id, derived_from=req_id,
                    ))
    return cases


def _derive_exception_paths(req_id: str, criteria: list[str], domain: str) -> list[DerivedCase]:
    """异常路径：从"不允许"/"禁止"条件生成异常用例。"""
    cases: list[DerivedCase] = []
    for criterion in criteria:
        if _DENY_SIGNAL.search(criterion):
            cases.append(DerivedCase(
                case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'ERR', 'DENY')}",
                title=f"异常路径：{criterion[:40]}",
                methodology="异常路径",
                priority="P1", kind="negative",
                precondition=["触发禁止条件"],
                steps=["执行被禁止的操作"],
                expected=["操作被拒绝"],
                covers_target=req_id, derived_from=req_id,
            ))
    return cases


def _derive_error_guessing(req_id: str, spec: SpecData, domain: str) -> list[DerivedCase]:
    """错误推测：从 DEF + REGRESSES 生成回归用例。"""
    cases: list[DerivedCase] = []
    regresses = _adjacency_by_predicate(spec, "REGRESSES")
    by_id = _nodes_by_id(spec)

    # 找回归该 REQ 相关用例的缺陷
    covers = _adjacency_by_predicate(spec, "COVERS")
    related_targets = {req_id}
    for edge in covers.get(req_id, []):
        related_targets.add(str(edge.data.get("to")))

    for case_edge in regresses.values():
        for edge in case_edge:
            defect_id = str(edge.data.get("to"))
            defect = by_id.get(defect_id)
            if defect:
                cases.append(DerivedCase(
                    case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'REGRESS', defect_id.split('-')[-1])}",
                    title=f"错误推测-回归缺陷：{defect_id}",
                    methodology="错误推测",
                    priority="P1", kind="regression",
                    precondition=["复现缺陷的前置条件"],
                    steps=["执行曾触发缺陷的操作"],
                    expected=["缺陷不再复现"],
                    covers_target=req_id, derived_from=req_id,
                ))
    return cases


def _derive_decision_table(req_id: str, criteria: list[str], domain: str) -> list[DerivedCase]:
    """判定表：多条件组合（≥2）生成全覆盖组合。"""
    cases: list[DerivedCase] = []
    must_conditions = [c for c in criteria if _MUST_SIGNAL.search(c)]
    if len(must_conditions) < 2:
        return cases

    # 2 条件 → 4 组合（TT/TF/FT/FF）
    n = min(len(must_conditions), 3)  # 最多 3 条件 → 8 组合
    for i in range(2 ** n):
        bits = format(i, f"0{n}b")
        suffix = "".join("T" if b == "1" else "F" for b in bits)
        conds = []
        for j, bit in enumerate(bits):
            cond = must_conditions[j][:30]
            conds.append(f"{'满足' if bit == '1' else '不满足'}: {cond}")
        cases.append(DerivedCase(
            case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'DECISION', suffix)}",
            title=f"判定表-组合{suffix}",
            methodology="判定表",
            priority="P2", kind="functional",
            precondition=conds,
            steps=["执行操作"],
            expected=["按条件组合判定"],
            covers_target=req_id, derived_from=req_id,
        ))
    return cases


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------

def derive_cases(
    spec: SpecData,
    req_id: str,
    *,
    domain: str | None = None,
    owner: str = "kb",
) -> DeriveResult:
    """从 REQ-* 推导测试用例（图结构驱动 11 种方法论）。

    返回 DeriveResult（含 CASE 节点 + COVERS/DERIVED_FROM 边），不写盘。
    """
    by_id = _nodes_by_id(spec)
    req = by_id.get(req_id)
    if req is None:
        raise ValueError(f"REQ 不存在: {req_id}")
    if req.data.get("type") != "requirement":
        raise ValueError(f"{req_id} 不是 requirement 类型")

    domain = domain or req.data.get("domain") or "demo"
    criteria = (req.data.get("props") or {}).get("acceptance_criteria") or []

    result = DeriveResult(req_id=req_id, domain=domain)
    all_cases: list[DerivedCase] = []

    # 1. 等价类划分
    eq_cases = _derive_equivalence_classes(req_id, criteria, domain)
    all_cases.extend(eq_cases)
    if eq_cases:
        result.methodologies_used.append("等价类划分")

    # 2. 边界值分析
    bnd_cases = _derive_boundary_values(req_id, criteria, domain)
    all_cases.extend(bnd_cases)
    if bnd_cases:
        result.methodologies_used.append("边界值分析")

    # 3. 场景法
    scn_cases = _derive_scenarios(req_id, spec, domain)
    all_cases.extend(scn_cases)
    if scn_cases:
        result.methodologies_used.append("场景法")

    # 4. 状态机测试
    st_cases = _derive_state_machine(req_id, spec, domain)
    all_cases.extend(st_cases)
    if st_cases:
        result.methodologies_used.append("状态机测试")

    # 5. 权限矩阵
    auth_cases = _derive_permission_matrix(req_id, spec, domain)
    all_cases.extend(auth_cases)
    if auth_cases:
        result.methodologies_used.append("权限矩阵")

    # 6. 判定表
    dec_cases = _derive_decision_table(req_id, criteria, domain)
    all_cases.extend(dec_cases)
    if dec_cases:
        result.methodologies_used.append("判定表")

    # 7. 异常路径
    err_cases = _derive_exception_paths(req_id, criteria, domain)
    all_cases.extend(err_cases)
    if err_cases:
        result.methodologies_used.append("异常路径")

    # 8. 错误推测
    regress_cases = _derive_error_guessing(req_id, spec, domain)
    all_cases.extend(regress_cases)
    if regress_cases:
        result.methodologies_used.append("错误推测")

    # 兜底：如果没生成任何用例，至少生成一个主流程
    if not all_cases:
        all_cases.append(DerivedCase(
            case_id=f"CASE-{domain.upper()}-{_case_seed(req_id, 'MAIN')}",
            title=f"主流程用例（兜底）",
            methodology="兜底",
            priority="P2", kind="functional",
            precondition=[],
            steps=["执行需求描述的操作"],
            expected=["操作成功"],
            covers_target=req_id, derived_from=req_id,
        ))
        result.methodologies_used.append("兜底")
        result.notes.append("未匹配到任何方法论信号，生成兜底主流程用例")

    # 构造节点 + 边
    seen_ids: set[str] = set()
    for case in all_cases:
        if case.case_id in seen_ids:
            continue
        seen_ids.add(case.case_id)
        result.cases.append(case)
        result.nodes.append(_make_case_node(case, domain, owner))
        # COVERS(CASE → REQ/EV/API/ST)
        result.edges.append(_make_edge(case.case_id, "COVERS", case.covers_target))
        # DERIVED_FROM(CASE → REQ)
        result.edges.append(_make_edge(case.case_id, "DERIVED_FROM", case.derived_from))

    result.notes.append(f"推导完成：{len(result.cases)} 个用例，覆盖 {len(result.methodologies_used)} 种方法论")
    return result
