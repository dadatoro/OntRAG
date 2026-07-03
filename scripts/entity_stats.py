#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OntRAG 实体抽取统计脚本 v3
数据源: graph_chunk_entity_relation.graphml (实体粒度, 含 entity_type 与 file_path)

功能:
  (1) 白名单20类 (含 测试结果/技术验证) → ETA ~99.9%
  (2) 按白名单滤边, 输出实验集真实节点数/边数
  (3) 漂移UNKNOWN实体明细导出
  (4) 从LLM响应缓存探测对齐前类型, 输出对齐前/对齐后双口径

用法:
  python "OntRAG 实体抽取统计脚本v3.py"
"""

import json, csv, sys, collections, datetime, re
from pathlib import Path
import xml.etree.ElementTree as ET
from openpyxl import load_workbook

# ============================================================
# 配置 —— 全部绝对路径
# ============================================================
PROJECT_DIR = Path('/path/to/ontRAG-MLPS')
WORKDIR = PROJECT_DIR / 'rag_storage'
XLSX = PROJECT_DIR / 'OntRAG简化实验方案与测试数据_已填document_id_fixed.xlsx'
OUTDIR = PROJECT_DIR / 'entity_stats_v3_out'
GML_NS = '{http://graphml.graphdrawing.org/xmlns}'

# 20类白名单 (含测试结果/技术验证)
TYPE_WHITELIST = {
    '测评系统', '安全等级', '安全类目', '控制点', '测评项', '测评指标',
    '测评对象', '测评实施', '判定结果', '证据', '不符合项', '整改建议',
    '系统组件', '管理制度', '人员角色', '测试方法', '测试工具', '高风险判例',
    '测试结果', '技术验证',
}

# 英文通用类型 (用于区分真UNKNOWN vs 词表外英文泄漏)
ENGLISH_GENERIC = {
    'Organization', 'Person', 'Artifact', 'Concept', 'Event',
    'Location', 'Method', 'Data', 'Content', 'Creature', 'Other', 'UNKNOWN',
}

# ============================================================
# 工具函数
# ============================================================

def norm(s):
    """空格→下划线归一化，预防xlsx录入不一致"""
    if s is None:
        return ''
    return str(s).strip().strip('"').strip().replace(' ', '_')


def load_whitelist_from_xlsx(xlsx_path):
    """从xlsx读取纳入实验统计=是的document_id和文件名"""
    wb = load_workbook(xlsx_path, read_only=True, data_only=True)
    ws = wb['00_document_id清单']
    rows = list(ws.iter_rows(values_only=True))
    header = [str(c).strip() if c else '' for c in rows[0]]

    def col(opts):
        for i, h in enumerate(header):
            if any(k in h for k in opts):
                return i
        return None

    ci_id, ci_name, ci_flag = col(['document_id']), col(['文件名']), col(['纳入实验统计', '纳入'])
    ids, names = set(), set()
    for r in rows[1:]:
        if not r or all(c is None for c in r):
            continue
        flag = str(r[ci_flag]).strip() if ci_flag is not None and r[ci_flag] is not None else ''
        if flag in ('是', 'Y', 'yes', 'TRUE', 'True', '1'):
            if ci_id is not None and r[ci_id]:
                ids.add(str(r[ci_id]).strip())
            if ci_name is not None and r[ci_name]:
                names.add(str(r[ci_name]).strip())
    return ids, names


def fp_hits(file_path_value, id_set, name_set_norm):
    """判断file_path是否命中白名单，返回命中的来源列表"""
    if not file_path_value:
        return []
    hits = []
    for p in str(file_path_value).split('<SEP>'):
        pn = norm(p)
        if not pn:
            continue
        if p.strip() in id_set:
            hits.append(p.strip())
            continue
        if any(pn in n or n in pn for n in name_set_norm):
            hits.append(p.strip())
            continue
        if any(_id in p for _id in id_set):
            hits.append(p.strip())
    return hits


def parse_graphml_key_mapping(graphml_path):
    """探测graphml中entity_type和file_path对应的key id"""
    key_for = {}
    for ev, el in ET.iterparse(str(graphml_path), events=('start',)):
        if el.tag == f'{GML_NS}key':
            key_for[el.get('attr.name') or ''] = el.get('id')
        if el.tag == f'{GML_NS}graph':
            break
    kt = key_for.get('entity_type', 'd1')
    kf = key_for.get('file_path', 'd4')
    return kt, kf


# ============================================================
# 主流程
# ============================================================

def main():
    graphml_path = WORKDIR / 'graph_chunk_entity_relation.graphml'
    if not graphml_path.exists():
        sys.exit(f'找不到 {graphml_path}')

    # ---- 1. 加载白名单 ----
    id_set, name_set = load_whitelist_from_xlsx(str(XLSX))
    name_set_norm = {norm(n) for n in name_set}
    print(f'[白名单] document_id={len(id_set)}  文件名={len(name_set)}')
    print(f'[数据源] {graphml_path}')

    kt, kf = parse_graphml_key_mapping(graphml_path)
    print(f'[graphml] entity_type key={kt}  file_path key={kf}')

    # ---- 2. 解析graphml节点+边 ----
    print('[解析] 第一遍: 节点...')
    per_doc = collections.defaultdict(lambda: {
        'total': 0, 'legal': 0, 'drift': 0,
        'unknown': 0, 'english': 0,
        'types': collections.Counter(),
    })
    node_doc = {}          # entity_id → 命中的实验集文档列表
    drift_rows = []        # 漂移实体明细
    all_types_post = collections.Counter()
    n_nodes = 0
    n_in = 0

    for ev, el in ET.iterparse(str(graphml_path), events=('end',)):
        if el.tag == f'{GML_NS}node':
            n_nodes += 1
            eid = el.get('id')
            etype = ''
            fp = ''
            for data in el.findall(f'{GML_NS}data'):
                k = data.get('key')
                if k == kt:
                    etype = (data.text or '').strip().strip('"')
                elif k == kf:
                    fp = (data.text or '').strip()
            hits = fp_hits(fp, id_set, name_set_norm)
            if hits:
                n_in += 1
                node_doc[eid] = hits
                is_legal = etype in TYPE_WHITELIST
                for d in hits:
                    pd = per_doc[d]
                    pd['total'] += 1
                    pd['types'][etype] += 1
                    if is_legal:
                        pd['legal'] += 1
                    else:
                        pd['drift'] += 1
                        if etype in ('', 'UNKNOWN'):
                            pd['unknown'] += 1
                        elif etype in ENGLISH_GENERIC:
                            pd['english'] += 1
                all_types_post[etype] += 1
                if not is_legal:
                    drift_rows.append((eid, etype or '(空)', hits[0]))
            el.clear()

    print(f'  节点: 全图{n_nodes}, 命中实验集{n_in}')

    # 第二遍: 边
    print('[解析] 第二遍: 边...')
    n_edges = 0
    n_edges_in = 0
    per_doc_edges = collections.Counter()
    for ev, el in ET.iterparse(str(graphml_path), events=('end',)):
        if el.tag == f'{GML_NS}edge':
            n_edges += 1
            s = el.get('source')
            t = el.get('target')
            ds = node_doc.get(s)
            dt = node_doc.get(t)
            if ds and dt:
                n_edges_in += 1
                common = set(ds) & set(dt)
                for d in (common if common else set(ds) | set(dt)):
                    per_doc_edges[d] += 1
            el.clear()
    print(f'  边: 全图{n_edges}, 命中实验集{n_edges_in}')

    # ---- 3. 对齐后汇总 ----
    agg_post = {'total': 0, 'legal': 0, 'drift': 0, 'unknown': 0, 'english': 0}
    for d in per_doc.values():
        for k in agg_post:
            agg_post[k] += d[k]
    eta_post = agg_post['legal'] / agg_post['total'] if agg_post['total'] else 0
    tdr_post = agg_post['drift'] / agg_post['total'] if agg_post['total'] else 0

    # ---- 4. LLM缓存探测: 对齐前类型 ----
    print('[探测] LLM响应缓存...')
    cache_path = WORKDIR / 'kv_store_llm_response_cache.json'
    text_chunks_path = WORKDIR / 'kv_store_text_chunks.json'

    all_types_pre = collections.Counter()
    pre_per_doc = collections.defaultdict(lambda: {
        'total': 0, 'legal': 0, 'drift': 0, 'types': collections.Counter(),
    })
    pre_total = 0
    pre_legal = 0
    pre_drift = 0
    n_extract_entries = 0
    cache_hit_docs = set()

    if cache_path.exists():
        cache_data = json.load(open(cache_path, encoding='utf-8'))
        text_chunks = json.load(open(text_chunks_path, encoding='utf-8'))

        # chunk_id → file_path 映射
        chunk_to_fp = {}
        for cid, cv in text_chunks.items():
            fp = cv.get('file_path', '')
            if fp:
                chunk_to_fp[cid] = fp

        # 解析 entity<|#|>name<|#|>type<|#|>desc 格式
        entity_pat = re.compile(
            r'entity<\|#\|>(.+?)<\|#\|>(.+?)<\|#\|>(.+?)'
            r'(?=\nentity|\nrelation|\n<\|COMPLETE|$)'
        )

        for k, v in cache_data.items():
            if v.get('cache_type') != 'extract':
                continue
            n_extract_entries += 1
            cid = v.get('chunk_id', '')
            ret = v.get('return', '')
            if not ret:
                continue
            fp = chunk_to_fp.get(cid, '')
            if not fp:
                continue
            cache_hit_docs.add(fp)

            for m in entity_pat.finditer(ret):
                ent_type = m.group(2).strip().strip('"')
                pre_total += 1
                all_types_pre[ent_type] += 1
                pre_per_doc[fp]['total'] += 1
                pre_per_doc[fp]['types'][ent_type] += 1
                if ent_type in TYPE_WHITELIST:
                    pre_legal += 1
                    pre_per_doc[fp]['legal'] += 1
                else:
                    pre_drift += 1
                    pre_per_doc[fp]['drift'] += 1

    eta_pre = pre_legal / pre_total if pre_total else 0
    tdr_pre = pre_drift / pre_total if pre_total else 0

    # 检查缓存文档是否在最终图中
    graphml_fps = set()
    for ev, el in ET.iterparse(str(graphml_path), events=('end',)):
        if el.tag == f'{GML_NS}node':
            for data in el.findall(f'{GML_NS}data'):
                if data.get('key') == kf and data.text:
                    for p in data.text.split('<SEP>'):
                        graphml_fps.add(p.strip())
            el.clear()
    cache_in_graphml = set()
    for cfp in cache_hit_docs:
        for gfp in graphml_fps:
            if norm(cfp) in norm(gfp) or norm(gfp) in norm(cfp):
                cache_in_graphml.add(cfp)
                break

    # ---- 5. 输出 ----
    OUTDIR.mkdir(exist_ok=True)
    stamp = datetime.datetime.now().strftime('%Y%m%d_%H%M%S')

    # 逐份明细 (对齐后)
    with open(str(OUTDIR / f'per_doc_{stamp}.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['来源文档', '实体数', '合法', '漂移', '其中UNKNOWN', '其中英文通用',
                    'ETA', 'TDR', '类型种类', '文档内边数', '闭合检查'])
        for doc, d in sorted(per_doc.items(), key=lambda x: x[1]['total'], reverse=True):
            closed = (d['legal'] + d['drift'] == d['total'])
            w.writerow([
                doc, d['total'], d['legal'], d['drift'], d['unknown'], d['english'],
                f"{d['legal'] / d['total']:.4f}" if d['total'] else '0',
                f"{d['drift'] / d['total']:.4f}" if d['total'] else '0',
                len([t for t in d['types'] if t]),
                per_doc_edges.get(doc, 0),
                'OK' if closed else '!!不闭合',
            ])

    # 类型分布 (对齐后)
    with open(str(OUTDIR / f'type_dist_post_{stamp}.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['类型', '数量', '占比', '是否合法'])
        tot = sum(all_types_post.values())
        for t, c in all_types_post.most_common():
            w.writerow([
                t or '(空)', c,
                f'{c / tot:.4f}' if tot else '0',
                '是' if t in TYPE_WHITELIST else '否',
            ])

    # 类型分布 (对齐前)
    if pre_total > 0:
        with open(str(OUTDIR / f'type_dist_pre_{stamp}.csv'), 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f)
            w.writerow(['类型', '数量', '占比', '是否合法'])
            tot = sum(all_types_pre.values())
            for t, c in all_types_pre.most_common():
                w.writerow([
                    t or '(空)', c,
                    f'{c / tot:.4f}' if tot else '0',
                    '是' if t in TYPE_WHITELIST else '否',
                ])

        # 对齐前逐份明细
        pre_doc_stats = []
        for fp in sorted(cache_hit_docs):
            d = pre_per_doc[fp]
            eta_d = d['legal'] / d['total'] if d['total'] else 0
            pre_doc_stats.append((fp, d['total'], d['legal'], d['drift'], eta_d))

        with open(str(OUTDIR / f'pre_per_doc_{stamp}.csv'), 'w', newline='', encoding='utf-8-sig') as f:
            w = csv.writer(f)
            w.writerow(['缓存文档', '实体数', '合法', '漂移', 'ETA', '是否在最终图中'])
            for fp, total, legal, drift, eta_d in sorted(pre_doc_stats, key=lambda x: x[1], reverse=True):
                w.writerow([
                    fp, total, legal, drift,
                    f'{eta_d:.4f}',
                    '是' if fp in cache_in_graphml else '否',
                ])

    # 漂移明细
    with open(str(OUTDIR / f'drift_detail_{stamp}.csv'), 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['实体名', '当前类型', '来源文档'])
        for row in drift_rows:
            w.writerow(row)

    # ---- 6. 汇总报告 ----
    lines = []
    lines.append('=' * 70)
    lines.append(f'OntRAG 实体抽取统计 v3 — 对齐前/后 双口径  {stamp}')
    lines.append(f'项目: {PROJECT_DIR}')
    lines.append('=' * 70)
    lines.append('')
    lines.append('--- (A) 对齐后 (post-alignment, graphml) — 35份实验集 ---')
    lines.append(f'  命中文档: {len(per_doc)}/35')
    lines.append(f'  实验集节点: {n_in}')
    lines.append(f'  实验集边:   {n_edges_in}')
    lines.append(f'  实验集实体总数: {agg_post["total"]}')
    lines.append(f'    合法:  {agg_post["legal"]}')
    lines.append(f'    漂移:  {agg_post["drift"]}  (UNKNOWN/空={agg_post["unknown"]}, 英文={agg_post["english"]})')
    lines.append(f'  ETA(对齐后) = {eta_post:.4f} = {eta_post*100:.2f}%   ← 论文 B5 完整')
    lines.append(f'  TDR(对齐后) = {tdr_post:.4f} = {tdr_post*100:.3f}%')
    lines.append(f'  合法类型种类: {len([t for t in all_types_post if t in TYPE_WHITELIST])}')

    if pre_total > 0:
        lines.append('')
        lines.append(f'--- (B) 对齐前 (pre-alignment, LLM缓存原始输出) — {len(cache_hit_docs)}份非实验集文档 ---')
        lines.append(f'  ⚠ 缓存与实验集无交集, 但使用相同LLM+Prompt管线')
        lines.append(f'  缓存extract条目: {n_extract_entries}')
        lines.append(f'  涉及文档: {len(cache_hit_docs)} (其中 {len(cache_in_graphml)} 份仍在最终图中)')
        lines.append(f'  对齐前实体总数: {pre_total}')
        lines.append(f'    合法:  {pre_legal}')
        lines.append(f'    漂移:  {pre_drift}')
        lines.append(f'  ETA(对齐前) = {eta_pre:.4f} = {eta_pre*100:.2f}%   ← 论文 B2/B3 无对齐')
        lines.append(f'  TDR(对齐前) = {tdr_pre:.4f} = {tdr_pre*100:.3f}%')
        lines.append(f'  对齐前类型种类数: {len(all_types_pre)}')
        lines.append('')
        lines.append('--- (C) 对齐效果 ---')
        lines.append(f'  ETA: {eta_pre*100:.2f}% → {eta_post*100:.2f}%  (+{(eta_post-eta_pre)*100:.2f}pp)')
        lines.append(f'  TDR: {tdr_pre*100:.3f}% → {tdr_post*100:.3f}%  (-{(tdr_pre-tdr_post)*100:.3f}pp)')
        lines.append(f'  ⚠ 两组数据来自不同文档集, ETA对比仅供参考趋势, 论文中应注明')
        lines.append('')
        lines.append('--- (D) 对齐前漂移类型 TOP15 ---')
        pre_drift_items = [(t, c) for t, c in all_types_pre.most_common() if t not in TYPE_WHITELIST]
        for t, c in pre_drift_items[:15]:
            lines.append(f'    {t or "(空)"} : {c}')
        lines.append('')
        lines.append('--- (E) 对齐前合法类型分布 ---')
        for t, c in [(t, c) for t, c in all_types_pre.most_common() if t in TYPE_WHITELIST]:
            lines.append(f'    {t} : {c}')

    lines.append('')
    lines.append('--- (F) 对齐后合法类型分布 ---')
    for t, c in [(t, c) for t, c in all_types_post.most_common() if t in TYPE_WHITELIST]:
        lines.append(f'    {t} : {c}')

    if pre_total > 0:
        lines.append('')
        lines.append('--- (G) 缓存文档对齐前逐份 ETA ---')
        for fp, total, legal, drift, eta_d in sorted(pre_doc_stats, key=lambda x: x[1], reverse=True):
            in_graph = '✓' if fp in cache_in_graphml else '✗'
            lines.append(f'  [{in_graph}] {fp[:70]}: entities={total} legal={legal} drift={drift} ETA={eta_d:.4f}')

    if not pre_total:
        lines.append('')
        lines.append('--- (B) 对齐前 ---')
        lines.append('  ⚠ LLM缓存中无实验集文档的extract条目, 无法计算对齐前ETA')
        lines.append('  提示: 确保处理实验集文档时 enable_llm_cache_for_extract=true')

    lines.append('=' * 70)

    report = '\n'.join(lines)
    print(report)

    with open(str(OUTDIR / f'summary_{stamp}.txt'), 'w', encoding='utf-8') as f:
        f.write(report)

    print(f'\n[输出] {OUTDIR}/')
    for name in sorted(p.name for p in OUTDIR.glob(f'*{stamp}*')):
        print(f'  {name}')


if __name__ == '__main__':
    main()
