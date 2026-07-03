#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
B类规则零触发根因诊断（在 Mac 上对真实图谱运行）
=================================================
判定 R2/R4/R9 实测0触发 = (a)图谱缺结构 还是 (b)规则查询名不匹配。
输入：注入版报告 ingest 后的 graphml。
用法：python diagnose_bclass.py <graph_chunk_entity_relation.graphml>
依赖：pip install networkx
"""
import sys, re
from collections import Counter

if len(sys.argv) < 2:
    print("用法: python diagnose_bclass.py <graphml路径>")
    sys.exit(1)
try:
    import networkx as nx
    G = nx.read_graphml(sys.argv[1])
except Exception as e:
    print("需要 networkx（pip install networkx）或路径有误：", e)
    sys.exit(1)

def ntype(n, d):
    return d.get("entity_type") or d.get("type") or "?"

print("\n图谱：%d 节点 / %d 边\n" % (G.number_of_nodes(), G.number_of_edges()))

types = Counter(ntype(n, d) for n, d in G.nodes(data=True))
print("=== 节点类型分布 ===")
for t, c in types.most_common():
    print("  %s: %d" % (t, c))

print("\n=== R9诊断：安全等级/定级 节点 ===")
lvl = [(n, d) for n, d in G.nodes(data=True)
       if any(k in (ntype(n, d) + str(n)) for k in ["安全等级","定级","SecurityLevel","保护等级"])]
print("  找到 %d 个定级相关节点" % len(lvl))
for n, d in lvl[:5]:
    desc = str(d.get("description", ""))[:120]
    has_sag = bool(re.search(r"[SAG]\s*[=＝]?\s*[1-5]", desc))
    print("    [%s] type=%s | %s" % (n, ntype(n, d), desc))
    print("      -> 含可比较S/A/G: " + ("是" if has_sag else "否(仅文本,无结构化S/A/G)"))

print("\n=== R2诊断：依赖关系边 ===")
edge_kw = Counter(); dep = []
for u, v, d in G.edges(data=True):
    kw = str(d.get("keywords", "")) + " " + str(d.get("description", ""))
    edge_kw[str(d.get("keywords", ""))[:20]] += 1
    if any(x in kw for x in ["依赖","depends","前置","支撑"]):
        dep.append((u, v, kw[:60]))
print("  含'依赖/前置'语义的边: %d" % len(dep))
for u, v, k in dep[:5]:
    print("    %s -> %s | %s" % (u, v, k))
print("  边keywords取样(前10):")
for k, c in edge_kw.most_common(10):
    print("    '%s': %d" % (k, c))

print("\n=== R4诊断：判定结果/证据 节点 ===")
verdict = [n for n, d in G.nodes(data=True) if "判定" in ntype(n, d) or "结果" in ntype(n, d)]
evid = [n for n, d in G.nodes(data=True) if "证据" in ntype(n, d) or "结果记录" in ntype(n, d)]
print("  判定结果类: %d  证据类: %d" % (len(verdict), len(evid)))

print("\n" + "=" * 60)
print("判读：")
print("  定级无S/A/G + 依赖边=0 + 无证据节点 -> (a)抽取schema不产出,需系统增强")
print("  结构其实在,只是名字与reasoning.py查询不一致 -> (b)命名不匹配,改查询名即可救")
print("  下一步:对照 reasoning.py 里 R2/R4/R9 实际查的 type/关系名")
print("=" * 60)
