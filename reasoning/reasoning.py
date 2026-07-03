"""
等保本体推理引擎 — 纯 Python 图模式匹配
基于 OWL SWRL 规则的轻量实现，无需外部推理机
按文档隔离推理，避免跨报告误判
"""
from __future__ import annotations
import logging
from collections import defaultdict
from typing import Any

logger = logging.getLogger("lightrag")

REASONING_RESULT = dict[str, Any]
REASONING_REPORT = list[REASONING_RESULT]

# 推理结果
RULE_NAMES = {
    "R1": "同组件跨章节矛盾检测",
    "R2": "依赖链逻辑矛盾检测",
    "R3": "高风险判例自动触发",
    "R4": "证据与结论不一致检测",
    "R5": "高风险导致结论不符合",
    "R7": "空口令高危判定",
    "R8": "测评超期检测",
    "R9": "定级一致性约束",
}

# ═══════════════════════════════════════════════════════════════
# R3 LLM 复核严格度配置（可微调）
# "strict": 宁可漏报不可误报，只有明确确认问题才判定为 true
# "balanced": 默认平衡（推荐）
# "loose": 宁可误报不可漏报，有疑似问题即判定为 true
# ═══════════════════════════════════════════════════════════════
REASONING_LLM_STRICTNESS = "strict"  # strict | balanced | loose

STRICTNESS_CONFIG = {
    "strict": {
        "label": "宁可漏报不可误报 — 只有描述中同时包含明确检查动作(经核查/经测试/检查发现)和明确否定结论(未配置/不存在/未使用)时才判定为 true",
        "default_verdict": False,
    },
    "balanced": {
        "label": "平衡模式 — 描述中有否定结论的证据即可判定为 true，不要求必须出现检查动作",
        "default_verdict": False,
    },
    "loose": {
        "label": "宁可误报不可漏报 — 只要描述匹配高风险关键词且未明确说明'不存在此问题'，即判定为 true",
        "default_verdict": True,
    },
}

# 高风险关键词模式（基于公网安[2025]2391号）
HIGH_RISK_PATTERNS = {
    "空口令": ("HR-6.4.1.1", "存在空口令、弱口令或通用口令", "立即修改口令策略，强制复杂度要求"),
    "弱口令": ("HR-6.4.1.1", "存在弱口令", "立即修改口令策略，强制复杂度要求"),
    "未配置备用电源": ("HR-6.1.3.1", "机房短期备用电力供应措施缺失", "配置UPS，至少满足断电后正常运行要求"),
    "无UPS": ("HR-6.1.3.1", "机房短期备用电力供应措施缺失", "配置UPS"),
    "未加密": ("HR-6.2.3.1", "重要数据传输未采用加密措施", "采用国密算法对传输数据进行加密"),
    "明文传输": ("HR-6.4.1.2", "鉴别信息明文传输", "采用加密协议保护鉴别信息传输"),
    "未安装杀毒": ("HR-6.4.4.1", "恶意代码防范措施缺失", "安装防恶意代码软件并保持更新"),
    "无备份": ("HR-6.4.3.1", "重要数据无本地备份措施", "建立本地数据备份机制"),
    "高危漏洞": ("HR-6.4.2.1", "存在可被利用的高危安全漏洞", "立即修补高危漏洞"),
    "未开启审计": ("HR-6.2.2.1", "安全审计功能未开启", "开启安全审计功能并配置日志记录"),
    "无门禁": ("HR-6.1.1.1", "机房出入口访问控制措施缺失", "安装电子门禁系统或安排专人值守"),
    "无防火墙": ("HR-6.3.1.1", "网络边界防护措施缺失", "部署防火墙等边界防护设备"),
    "未定期测评": ("HR-6.5.1.1", "未定期进行等级测评", "按等级保护要求定期开展测评"),
}

# 判定结果负面关键词（用于证据-结论矛盾检测）
NEGATIVE_KEYWORDS = ["未", "不", "没有", "无", "缺失", "缺少", "失败", "错误", "异常", "无法", "不能", "禁止"]


async def run_reasoning(graph: Any = None, use_llm_func: callable = None, filter_doc: str = None, **kwargs) -> REASONING_REPORT:
    """按文档隔离执行全部推理规则。filter_doc 为空时全文档推理，否则只推理指定文档。use_llm_func 用于 R3 LLM 二次确认（可选）。"""
    if graph is None:
        logger.warning("Reasoning: no graph provided, skipping")
        return []

    idx, doc_names = _build_index(graph)
    results: REASONING_REPORT = []

    docs_to_check = [filter_doc] if filter_doc else sorted(doc_names)
    for doc_name in docs_to_check:
        if doc_name not in doc_names:
            continue
        didx = _doc_sub_index(idx, doc_name)
        if not didx["nodes"]:
            continue
        results.extend(_rule1_cross_component_contradiction(didx, doc_name))
        results.extend(_rule2_dependency_chain(didx, doc_name))
        # R3: 如果有 LLM 则用 LLM 验证，否则用快速关键词匹配
        if use_llm_func:
            results.extend(await _rule3_high_risk_trigger_llm(didx, doc_name, use_llm_func))
        else:
            results.extend(_rule3_high_risk_trigger(didx, doc_name))
        results.extend(_rule4_evidence_conclusion_mismatch(didx, doc_name))
        results.extend(_rule5_high_risk_implies_nonconformant(didx, doc_name))
        results.extend(_rule7_empty_password_high_risk(didx, doc_name))
        results.extend(_rule8_assessment_overdue(didx, doc_name))
        results.extend(_rule9_level_consistency(didx, doc_name))

    scope = f"doc '{filter_doc}'" if filter_doc else f"{len(doc_names)} documents"
    logger.info(f"Reasoning: {len(results)} issues across {scope} (per-doc scoped)")
    return results


# ═══════════════════════════════════════════════════════════════
# 索引构建
# ═══════════════════════════════════════════════════════════════

def _build_index(graph: Any) -> tuple[dict, set[str]]:
    """构建全图索引 + 文档列表"""
    import networkx as nx

    idx = {
        "by_type": defaultdict(list),
        "by_name": {},
        "edges_from": defaultdict(list),
        "edges_to": defaultdict(list),
        "node_attrs": {},
        "node_type": {},
        "node_docs": {},           # node_id -> set of doc names
    }
    doc_names: set[str] = set()

    if hasattr(graph, "nodes"):
        nodes_iter = graph.nodes(data=True)
        edges_iter = graph.edges(data=True)
    elif hasattr(graph, "_graph"):
        g = graph._graph
        nodes_iter = g.nodes(data=True)
        edges_iter = g.edges(data=True)
    else:
        return idx, doc_names

    for node_id, attrs in nodes_iter:
        etype = (attrs.get("entity_type") or attrs.get("type") or "").strip()
        idx["by_type"][etype].append(node_id)
        idx["node_attrs"][node_id] = attrs
        idx["node_type"][node_id] = etype
        name = attrs.get("entity_id") or attrs.get("label") or str(node_id)
        idx["by_name"][name] = node_id

        # 解析文档归属
        fp = attrs.get("file_path") or ""
        docs = set(d.strip() for d in fp.split("<SEP>") if d.strip())
        idx["node_docs"][node_id] = docs
        doc_names.update(docs)

    for src, tgt, attrs in edges_iter:
        kw = (attrs.get("keywords") or "").strip()
        desc = (attrs.get("description") or "").strip()
        idx["edges_from"][src].append((tgt, kw, desc))
        idx["edges_to"][tgt].append((src, kw, desc))

    return idx, doc_names


def _doc_sub_index(idx: dict, doc_name: str) -> dict:
    """从全图索引中抽取单个文档的子索引"""
    didx = {
        "by_type": defaultdict(list),
        "by_name": {},
        "edges_from": defaultdict(list),
        "edges_to": defaultdict(list),
        "node_attrs": {},
        "node_type": {},
        "nodes": [],
    }
    has_doc_nodes = set()
    for node_id, docs in idx["node_docs"].items():
        if doc_name in docs:
            has_doc_nodes.add(node_id)

    for node_id in has_doc_nodes:
        etype = idx["node_type"].get(node_id, "unknown")
        didx["by_type"][etype].append(node_id)
        didx["node_attrs"][node_id] = idx["node_attrs"][node_id]
        didx["node_type"][node_id] = etype
        didx["nodes"].append(node_id)
        name = idx["node_attrs"].get(node_id, {}).get("entity_id") or str(node_id)
        didx["by_name"][name] = node_id

    # 边也按端点归属过滤
    for src, tgt_list in idx["edges_from"].items():
        if src not in has_doc_nodes:
            continue
        for tgt, kw, desc in tgt_list:
            if tgt not in has_doc_nodes:
                continue
            didx["edges_from"][src].append((tgt, kw, desc))
            didx["edges_to"][tgt].append((src, kw, desc))

    return didx


# ═══════════════════════════════════════════════════════════════
# 辅助函数
# ═══════════════════════════════════════════════════════════════

def _node_name(idx: dict, node_id: str) -> str:
    attrs = idx["node_attrs"].get(node_id, {})
    return attrs.get("entity_id") or attrs.get("label") or node_id

def _node_type(idx: dict, node_id: str) -> str:
    return idx["node_type"].get(node_id, "unknown")

def _make_result(rule_id: str, severity: str, entity: str, detail: str, doc: str = "", suggestion: str = "") -> dict:
    return {
        "rule_id": rule_id,
        "rule_name": RULE_NAMES.get(rule_id, rule_id),
        "severity": severity,
        "document": doc,
        "entity": entity,
        "detail": detail,
        "suggestion": suggestion,
    }


# ═══════════════════════════════════════════════════════════════
# Rule 1: 同组件跨章节矛盾检测
# ═══════════════════════════════════════════════════════════════
def _rule1_cross_component_contradiction(idx: dict, doc: str) -> list[dict]:
    results = []
    seen_conflicts = set()  # Dedup: component+item pair
    components = idx["by_type"].get("系统组件", [])
    for comp in components:
        ref_items = []
        for tgt, kw, _desc in idx["edges_to"].get(comp, []):
            if _node_type(idx, tgt) in ("测评项",) and "同组件引用" in kw:
                ref_items.append(tgt)
        if len(ref_items) < 2:
            continue
        results_map = {}
        for item in ref_items:
            for tgt, kw, _desc in idx["edges_from"].get(item, []):
                if _node_type(idx, tgt) in ("判定结果",) and "有判定结果" in kw:
                    results_map[item] = _node_name(idx, tgt)
                    break
        # 为每个测评项找其控制点（用于同控制点约束）
        item_to_cp = {}
        for item in ref_items:
            for tgt, kw, _ in list(idx["edges_from"].get(item, [])) + list(idx["edges_to"].get(item, [])):
                if _node_type(idx, tgt) in ("控制点",) and "控制点" in kw:
                    item_to_cp[item] = tgt
                    break

        items_list = list(results_map.items())
        for i in range(len(items_list)):
            for j in range(i + 1, len(items_list)):
                r1, r2 = items_list[i][1], items_list[j][1]
                r1_conformant = r1 == "符合"
                r2_conformant = r2 == "符合"
                r1_nonconformant = r1 == "不符合"
                r2_nonconformant = r2 == "不符合"
                if not ((r1_conformant and r2_nonconformant) or (r2_conformant and r1_nonconformant)):
                    continue
                # 同组件+同控制点约束: 只当两个测评项属于同一控制点时才判矛盾
                item1, item2 = items_list[i][0], items_list[j][0]
                cp1 = item_to_cp.get(item1)
                cp2 = item_to_cp.get(item2)
                if cp1 and cp2 and cp1 == cp2:
                    name1 = _node_name(idx, item1)
                    name2 = _node_name(idx, item2)
                    conflict_key = (comp, cp1, name1, name2)
                else:
                    # 不同控制点: 仅当同名指标（同一测评项ID跨章节出现）时判矛盾
                    name1 = _node_name(idx, item1)
                    name2 = _node_name(idx, item2)
                    # 检查名称是否指同一指标（如 T001, 身份鉴别-a）
                    name1_core = name1[:15] if len(name1) > 15 else name1
                    name2_core = name2[:15] if len(name2) > 15 else name2
                    if name1_core != name2_core:
                        continue  # 不同指标不判矛盾
                    conflict_key = (comp, name1, name2)
                if conflict_key in seen_conflicts:
                    continue
                seen_conflicts.add(conflict_key)
                results.append(_make_result(
                    "R1", "high", _node_name(idx, comp),
                    f"'{name1}'({r1}) vs '{name2}'({r2})",
                    doc, f"复核两项测评方法是否一致"
                ))
    return results


# ═══════════════════════════════════════════════════════════════
# Rule 2: 依赖链矛盾检测
# ═══════════════════════════════════════════════════════════════
def _rule2_dependency_chain(idx: dict, doc: str) -> list[dict]:
    results = []
    items = idx["by_type"].get("测评项", [])
    seen_pairs = set()
    for item_a in items:
        # 检查双向边: item_a → dep_b 或 dep_b → item_a
        all_deps = []
        for tgt, kw, _desc in idx["edges_from"].get(item_a, []):
            if _node_type(idx, tgt) in ("测评项",) and ("依赖" in kw or "依赖" in _desc):
                all_deps.append((tgt, "forward"))
        for src, kw, _desc in idx["edges_to"].get(item_a, []):
            if _node_type(idx, src) in ("测评项",) and ("依赖" in kw or "依赖" in _desc):
                all_deps.append((src, "backward"))
        if not all_deps:
            continue
        for dep_b, direction in all_deps:
            # item_a 依赖 dep_b: 若item_a符合但dep_b不符合 → 矛盾
            result_a = None
            for tgt, kw_a, _ in idx["edges_from"].get(item_a, []):
                if _node_type(idx, tgt) in ("判定结果",) and "有判定结果" in kw_a:
                    result_a = _node_name(idx, tgt)
                    break
            result_b = None
            for tgt, kw_b, _ in idx["edges_from"].get(dep_b, []):
                if _node_type(idx, tgt) in ("判定结果",) and "有判定结果" in kw_b:
                    result_b = _node_name(idx, tgt)
                    break
            if result_a and result_b and result_a == "符合" and result_b == "不符合":
                pair_key = (item_a, dep_b)
                if pair_key in seen_pairs:
                    continue
                seen_pairs.add(pair_key)
                results.append(_make_result(
                    "R2", "high", _node_name(idx, item_a),
                    f"'{_node_name(idx, item_a)}'({result_a})依赖'{_node_name(idx, dep_b)}'({result_b})",
                    doc, f"依赖项'{_node_name(idx, dep_b)}'不通过时，'{_node_name(idx, item_a)}'不应通过"
                ))
    return results


# ═══════════════════════════════════════════════════════════════
# Rule 3: 高风险判例自动触发
# ═══════════════════════════════════════════════════════════════
def _rule3_high_risk_trigger(idx: dict, doc: str) -> list[dict]:
    results = []
    seen_hr_ids = set()
    nc_items = idx["by_type"].get("不符合项", [])
    for nc in nc_items:
        nc_name = _node_name(idx, nc).lower()
        nc_desc = idx["node_attrs"].get(nc, {}).get("description", "").lower()
        for pattern, (hr_id, hr_desc, suggestion) in HIGH_RISK_PATTERNS.items():
            if pattern.lower() in nc_name or pattern.lower() in nc_desc:
                if hr_id not in seen_hr_ids:
                    seen_hr_ids.add(hr_id)
                    results.append(_make_result("R3", "high", _node_name(idx, nc),
                        f"触发判例 {hr_id}: {hr_desc}", doc, suggestion))
                break
    return results


async def _rule3_high_risk_trigger_llm(idx: dict, doc: str, use_llm_func: callable = None) -> list[dict]:
    """先用关键词粗筛候选不符合项，再用LLM判断是否构成真实高危"""
    if use_llm_func is None:
        return _rule3_high_risk_trigger(idx, doc)

    strictness = STRICTNESS_CONFIG.get(REASONING_LLM_STRICTNESS, STRICTNESS_CONFIG["balanced"])

    candidates = []
    nc_items = idx["by_type"].get("不符合项", [])
    for nc in nc_items:
        nc_name = _node_name(idx, nc)
        nc_desc = idx["node_attrs"].get(nc, {}).get("description", "")
        for pattern, (hr_id, hr_desc, suggestion) in HIGH_RISK_PATTERNS.items():
            if pattern.lower() in (nc_name + nc_desc).lower():
                # 找到关联的测评项和测评对象
                related_items = []
                related_targets = []
                for src, kw, _desc in idx["edges_to"].get(nc, []):
                    if _node_type(idx, src) == "测评项" and "不符合项" in kw:
                        rel_name = _node_name(idx, src)
                        rel_desc = idx["node_attrs"].get(src, {}).get("description", "")[:150]
                        related_items.append(f"{rel_name}: {rel_desc}")
                for tgt, kw, _desc in idx["edges_from"].get(nc, []):
                    if _node_type(idx, tgt) == "测评项" and "有不符合项" in kw:
                        rel_name = _node_name(idx, tgt)
                        rel_desc = idx["node_attrs"].get(tgt, {}).get("description", "")[:150]
                        related_items.append(f"{rel_name}: {rel_desc}")

                candidates.append({
                    "nc_name": nc_name, "nc_desc": nc_desc[:200],
                    "pattern": pattern, "hr_id": hr_id, "hr_desc": hr_desc, "suggestion": suggestion,
                    "items": related_items[:3],
                })
                break

    if not candidates:
        return []

    seen = set()
    unique = []
    for c in candidates:
        if c["hr_id"] not in seen:
            seen.add(c["hr_id"])
            unique.append(c)
    candidates = unique

    prompt_parts = [
        "判断以下不符合项是否为**已确认的真实高危风险**（而非标准要求描述或检查方法描述）。\n",
        "---判定标准（必须严格遵守）---\n",
        "1. 若描述中出现'要求''应''需''必须'等词且未说明'已发现''确认存在''经核查发现' → false（这是标准要求，不是已确认的问题）\n",
        "2. 若描述中出现'经核查''经测试''经访谈确认''检查发现''现场核查发现'等实际检查动作的表述 → 可能是 true（需看是否有明确的未满足结论）\n",
        "3. 若描述中出现'未配置''未启用''未部署''未使用''不存在'等明确否定的结论性表述 → 更可能是 true\n",
        "4. 若描述同时包含'要求'和'但'/'然而'/'不过'，需判断'但'之后的部分是否描述了实际发现的问题 → 有明确问题则为 true\n",
        "5. 若不确定（既像要求描述又像问题描述），默认判定为 false（宁可漏报不可误报）\n",
        f"---当前严格度: {strictness['label']}---\n",
    ]
    for i, c in enumerate(candidates):
        prompt_parts.append(
            f"#{i+1}「{c['nc_name']}」描述：{c['nc_desc'][:300]}\n"
            f"  关联测评项：{'; '.join(c['items']) if c['items'] else '无'}\n"
            f"  匹配判例：{c['hr_id']}: {c['hr_desc']}\n"
        )
    prompt_parts.append(
        "\n请严格按判定标准逐一分析。只有描述中明确包含'检查发现'类型的确认语句+明确的否定结论时，才判定为 true。"
        "返回JSON: {\"1\": true/false, \"2\": true/false, ...}"
    )

    try:
        from lightrag.utils import use_llm_func_with_cache
        result, _ = await use_llm_func_with_cache(
            "\n".join(prompt_parts), use_llm_func,
            system_prompt=(
                "你是网络安全等级保护2.0（等保2.0）测评报告审核专家。"
                "你的任务是严格区分'标准条款要求描述'和'经核查确认的实际问题'。"
                "标准条款只是说'应配置访问控制策略'，不等于报告确认了'未配置访问控制策略'。"
                "只有报告明确描述了核查发现的具体问题，才能判定为真实高危风险。"
                "如果对描述的性质有疑虑，默认判定为无风险。只返回JSON。"
            ),
            cache_type="reasoning_llm",
        )
        import json_repair
        verdict = json_repair.loads(result) if isinstance(result, str) else {}
    except Exception as e:
        logger.warning(f"R3 LLM validation failed: {e}")
        return _rule3_high_risk_trigger(idx, doc)

    results = []
    for i, c in enumerate(candidates):
        key = str(i + 1)
        if verdict.get(key, verdict.get(f"#{key}", False)):
            context_parts = []
            if c["items"]:
                context_parts.append(f"关联: {c['items'][0][:80]}")
            context = " | ".join(context_parts) if context_parts else ""
            results.append(_make_result("R3", "high", c["nc_name"],
                f"触发判例 {c['hr_id']}: {c['hr_desc']}" + (f" | {context}" if context else ""),
                doc, c["suggestion"]))

    return results


# ═══════════════════════════════════════════════════════════════
# Rule 4: 证据与结论不一致检测
# ═══════════════════════════════════════════════════════════════
def _rule4_evidence_conclusion_mismatch(idx: dict, doc: str) -> list[dict]:
    results = []
    # Use actual graph edge keywords for evidence connections
    EVIDENCE_KW = {"有证据", "证据支持", "支持证据", "backed_by", "基于证据", "有证据支持"}
    for result_node in idx["by_type"].get("判定结果", []):
        if _node_name(idx, result_node) != "符合":
            continue
        # Check both edge directions for evidence connections
        evidence_nodes = []
        for tgt, kw, _ in idx["edges_to"].get(result_node, []):
            if _node_type(idx, tgt) in ("证据",) and any(ek in kw for ek in EVIDENCE_KW):
                evidence_nodes.append(tgt)
        for src, kw, _ in idx["edges_from"].get(result_node, []):
            if _node_type(idx, src) in ("证据",) and any(ek in kw for ek in EVIDENCE_KW):
                evidence_nodes.append(src)
        for evidence_node in evidence_nodes:
            evidence_desc = idx["node_attrs"].get(evidence_node, {}).get("description", "")
            if not evidence_desc:
                continue
            matches = [k for k in NEGATIVE_KEYWORDS if k in evidence_desc]
            if matches:
                results.append(_make_result(
                    "R4", "medium", _node_name(idx, result_node),
                    f"判定符合但证据含否定词{matches}", doc, "核实证据与结论一致性"
                ))
    return results


# ═══════════════════════════════════════════════════════════════
# Rule 5: 高风险导致结论应为不符合
# ═══════════════════════════════════════════════════════════════
def _rule5_high_risk_implies_nonconformant(idx: dict, doc: str) -> list[dict]:
    results = []
    high_risks = _rule3_high_risk_trigger(idx, doc)
    if not high_risks:
        return results
    for sys_node in idx["by_type"].get("测评系统", []):
        conclusion = None
        for tgt, kw, _ in idx["edges_from"].get(sys_node, []):
            if _node_type(idx, tgt) in ("测评结论",) and "结论" in kw:
                conclusion = _node_name(idx, tgt)
                break
        if conclusion and "不符合" not in conclusion:
            results.append(_make_result(
                "R5", "high", _node_name(idx, sys_node),
                f"存在{len(high_risks)}个高风险不符合项但结论为'{conclusion}'",
                doc, "高风险项应导致整体结论为'不符合'"
            ))
    return results


# ═══════════════════════════════════════════════════════════════
# Rule 7: 空口令高危判定
# ═══════════════════════════════════════════════════════════════
def _rule7_empty_password_high_risk(idx: dict, doc: str) -> list[dict]:
    results = []
    for item in idx["by_type"].get("测评项", []):
        item_name = _node_name(idx, item)
        item_desc = idx["node_attrs"].get(item, {}).get("description", "")
        if "身份鉴别" not in item_name and "身份鉴别" not in item_desc:
            continue
        # 条件1: 该测评项的判定结果为"不符合"(双向查边)
        has_nonconformant = False
        for tgt, kw, _ in list(idx["edges_from"].get(item, [])) + list(idx["edges_to"].get(item, [])):
            if _node_type(idx, tgt) == "判定结果" and "不符合" in _node_name(idx, tgt):
                has_nonconformant = True
                break
        if not has_nonconformant:
            continue
        # 条件2: 该测评项关联的不符合项含空口令/弱口令(双向查边)
        nc_candidates = list(idx["edges_from"].get(item, [])) + list(idx["edges_to"].get(item, []))
        for nc, kw_nc, _ in nc_candidates:
            if _node_type(idx, nc) != "不符合项":
                continue
            nc_name = _node_name(idx, nc).lower()
            nc_desc = idx["node_attrs"].get(nc, {}).get("description", "").lower()
            if "空口令" in nc_name or "空口令" in nc_desc or "弱口令" in nc_name:
                results.append(_make_result(
                    "R7", "high", _node_name(idx, item),
                    f"身份鉴别存在空口令/弱口令: {_node_name(idx, nc)}",
                    doc, "HR-6.4.1.1: 立即修改口令策略"
                ))
    return results


# ═══════════════════════════════════════════════════════════════
# Rule 8: 测评超期检测
# ═══════════════════════════════════════════════════════════════
def _rule8_assessment_overdue(idx: dict, doc: str) -> list[dict]:
    results = []
    for sys_node in idx["by_type"].get("测评系统", []):
        sys_desc = idx["node_attrs"].get(sys_node, {}).get("description", "").lower()
        is_l3 = any(kw in sys_desc for kw in ["第三级", "三级", "l3", "s3", "四级", "五级", "l4", "l5"])
        if not is_l3:
            continue
        for tgt, kw, _ in idx["edges_from"].get(sys_node, []):
            if _node_type(idx, tgt) not in ("控制点",):
                continue
            tgt_name = _node_name(idx, tgt)
            tgt_desc = idx["node_attrs"].get(tgt, {}).get("description", "")
            if "等级测评" in tgt_name or "等级测评" in tgt_desc:
                results.append(_make_result(
                    "R8", "medium", _node_name(idx, sys_node),
                    f"三级及以上系统需关注测评频次(每年一次)", doc, "检查最近测评日期"
                ))
    return results


# ═══════════════════════════════════════════════════════════════
# Rule 9: 定级一致性约束 Sx≤Gz, Ay≤Gz
# ═══════════════════════════════════════════════════════════════
def _rule9_level_consistency(idx: dict, doc: str) -> list[dict]:
    results = []
    import re
    LEVEL_VALUE = {"一": 1, "二": 2, "三": 3, "四": 4, "五": 5,
                   "1": 1, "2": 2, "3": 3, "4": 4, "5": 5}
    for lvl_node in idx["by_type"].get("安全等级", []):
        lvl_name = _node_name(idx, lvl_node)
        # Parse S/A/G from node name (e.g. "第三级(S3A2)", "S3A2G3")
        # Try structured format first: S\dA\dG?\d?
        m = re.search(r'[Ss](\d)[Aa](\d)[Gg]?(\d)?', lvl_name)
        if not m:
            # Also check description for S/A/G pattern
            lvl_desc = idx["node_attrs"].get(lvl_node, {}).get("description", "")
            m = re.search(r'[Ss](\d)[Aa](\d)[Gg]?(\d)?', lvl_name + lvl_desc)
        if not m:
            continue
        s_val = LEVEL_VALUE.get(m.group(1))
        a_val = LEVEL_VALUE.get(m.group(2))
        g_val = LEVEL_VALUE.get(m.group(3)) if m.group(3) else s_val  # default G=S
        if s_val is None or a_val is None or g_val is None:
            continue
        violations = []
        if s_val > g_val:
            violations.append(f"S{s_val} > G{g_val}")
        if a_val > g_val:
            violations.append(f"A{a_val} > G{g_val}")
        if violations:
            code = f"S{s_val}A{a_val}G{g_val}"
            results.append(_make_result(
                "R9", "high", lvl_name,
                f"定级{code}违反一致性约束: {', '.join(violations)}",
                doc, f"S和A等级不应超过G等级，建议调整为S{min(s_val,g_val)}A{min(a_val,g_val)}G{g_val}"
            ))
    return results

# >>> R3_EXTRA_PATTERNS_AUTO_MERGED >>>
# 由 r3_online_retest.py writeback 自动并入
try:
    HIGH_RISK_PATTERNS
except NameError:
    HIGH_RISK_PATTERNS = {}
HIGH_RISK_PATTERNS.update({
    '未提供异地备份': ('HR-6.4.3.1', '重要数据无异地备份措施', '建立异地数据备份机制'),
    '未实现实时异地备份': ('HR-6.4.3.1', '重要数据无异地实时备份', '建立异地实时备份'),
    '未采取异地备份': ('HR-6.4.3.1', '重要数据无异地备份措施', '建立异地数据备份机制'),
    '未提供重要数据的异地备份': ('HR-6.4.3.1', '重要数据无异地备份', '建立异地数据备份机制'),
    '未提供重要业务数据的异地备份': ('HR-6.4.3.1', '重要业务数据无异地备份', '建立异地数据备份机制'),
    '未提供重要个人信息的异地备份': ('HR-6.4.3.1', '重要个人信息无异地备份', '建立异地数据备份机制'),
    '未本地保存': ('HR-6.4.3.1', '云上业务数据未在本地保存备份', '本地留存业务数据备份'),
    '未将数据脱离云平台保存': ('HR-6.4.3.1', '云上数据未脱离云本地保存', '本地留存业务数据备份'),
    '未脱离云环境备份': ('HR-6.4.3.1', '云上数据未脱离云备份', '本地留存业务数据备份'),
    '未部署网络防病毒': ('HR-6.4.4.1', '网络层恶意代码防护缺失', '部署网络防病毒'),
    '未在网络边界处部署恶意代码': ('HR-6.4.4.1', '网络边界恶意代码防护缺失', '边界部署恶意代码检测'),
    '未在网络边界处部署恶意代码产品': ('HR-6.4.4.1', '网络边界恶意代码防护缺失', '边界部署恶意代码检测'),
    '未对网络关键节点处恶意代码': ('HR-6.4.4.1', '关键节点恶意代码防护缺失', '关键节点部署恶意代码检测'),
    '无法对网络层恶意代码进行检测': ('HR-6.4.4.1', '网络层恶意代码无法检测清除', '部署网络防病毒'),
    '未配置加密算法': ('HR-6.2.3.1', '传输未配置加密算法保保密性', '采用国密算法加密'),
    '未配置散列算法': ('HR-6.2.3.1', '传输未配置散列算法保完整性', '配置散列校验'),
    '未启用SSL': ('HR-6.2.3.1', '传输未启用SSL加密', '启用SSL/TLS加密'),
    '未配置SSL': ('HR-6.2.3.1', '传输未配置SSL加密', '启用SSL/TLS加密'),
    '未能定期进行等级测评': ('HR-6.5.1.1', '未按规定定期开展等级测评', '按规定定期测评'),
    '未进行等级测评': ('HR-6.5.1.1', '未开展等级测评', '按规定定期测评'),
})
# <<< R3_EXTRA_PATTERNS_AUTO_MERGED <<<
