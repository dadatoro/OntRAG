#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E2 金标准构建器（A 类规则 R3/R5/R7/R8）
================================================
设计原则：金标准**直接从交付级 docx 表格独立构建**，不经过知识图谱的合并 description，
因此天然不受"跨文档同名实体合并污染"影响。系统检测命中（无论是否被污染）再与此金标准
比对评分——污染导致的误命中将正确地落为系统 FP，这是最诚实的评测口径。

输入：5 份标注子集 docx（与脚本同目录）
输出：report_findings.csv —— 逐报告"真实不符合项"清单（不符合/部分符合行，逐字核查原文）
      含 13 类高危关键词初筛标记（仅作召回提示，最终高危判定由 LLM 预标注 + 专家复核决定）

注意：本脚本只解析 docx，不修改任何线上系统 / 推理引擎。
"""
import zipfile, re, csv, glob, os, hashlib
from collections import Counter, defaultdict

# 5 份标注子集：文件名关键词 -> 匿名报告代号（真实单位名已脱敏为 M1-M5）
# 说明：本仓库公开版隐去真实报告文件名与被测单位标识；如需复现，请将下方
#       键替换为你本地报告的文件名关键词，值保留为匿名代号即可。
SUBSET = {
    'M1_KEY': 'M1',  # 匿名报告
    'M2_KEY': 'M2',  # 匿名报告
    'M3_KEY': 'M3',  # 匿名报告
    'M4_KEY': 'M4',  # 匿名报告
    'M5_KEY': 'M5',  # 匿名报告
}

# 13 类高危关键词（公网安[2025]2391 判例，与 reasoning.py HIGH_RISK_PATTERNS 对齐）
HIGH_RISK = {
    'HR-6.4.1.1': ['空口令', '弱口令', '通用口令'],
    'HR-6.1.3.1': ['未配置备用电源', '无UPS', '无ups'],
    'HR-6.2.3.1': ['未加密', '未采用加密', '未启用SSL', '未启用ssl', '明文存储'],
    'HR-6.4.1.2': ['明文传输', '明文'],
    'HR-6.4.4.1': ['未安装杀毒', '未安装防恶意', '恶意代码防范措施缺失'],
    'HR-6.4.3.1': ['无备份', '未备份', '无本地备份'],
    'HR-6.4.2.1': ['高危漏洞', '高风险漏洞'],
    'HR-6.2.2.1': ['未开启审计', '未开启安全审计', '审计功能未开启', '日志未开启'],
    'HR-6.1.1.1': ['无门禁', '未设置门禁'],
    'HR-6.3.1.1': ['无防火墙', '未部署防火墙'],
    'HR-6.5.1.1': ['未定期测评', '未开展测评', '未进行等级测评'],
}
VERDICTS = {'符合', '不符合', '部分符合', '不适用'}


def celltext(tc_xml):
    return ''.join(re.findall(r'<w:t[^>]*>([^<]*)</w:t>', tc_xml)).strip()


def parse_tables(xml):
    tables = []
    for tbl in re.findall(r'<w:tbl>.*?</w:tbl>', xml, re.S):
        rows = []
        for tr in re.findall(r'<w:tr[ >].*?</w:tr>', tbl, re.S):
            cells = [celltext(tc) for tc in re.findall(r'<w:tc>.*?</w:tc>', tr, re.S)]
            rows.append(cells)
        tables.append(rows)
    return tables


def report_label(fname):
    for kw, lab in SUBSET.items():
        if kw in fname:
            return lab
    return None


def hr_match(text):
    """返回命中的判例编号:关键词列表"""
    hits = []
    for hr_id, kws in HIGH_RISK.items():
        for kw in kws:
            if kw in text:
                hits.append(f'{hr_id}:{kw}')
    return hits


def extract_findings(path):
    with zipfile.ZipFile(path) as z:
        xml = z.read('word/document.xml').decode('utf-8', 'ignore')
    tables = parse_tables(xml)
    findings = []
    seen = set()
    for t in tables:
        last_cp = ''  # 控制点/层面：合并单元向下继承
        for r in t:
            if len(r) != 4 or r[3] not in VERDICTS:
                continue
            cp, req, check, verdict = r[0].strip(), r[1].strip(), r[2].strip(), r[3].strip()
            if cp:
                last_cp = cp
            else:
                cp = last_cp
            if verdict not in ('不符合', '部分符合'):
                continue
            # 去重：同 (要求, 核查, 判定) 视为同一行（docx 内常有重复汇总表）
            key = hashlib.md5((req + '|' + check + '|' + verdict).encode()).hexdigest()
            if key in seen:
                continue
            seen.add(key)
            hits = hr_match(req + ' ' + check)
            findings.append({
                'control': cp, 'req': req, 'check': check,
                'verdict': verdict, 'hr_hits': '; '.join(hits),
            })
    return findings


def main():
    docs = sorted(glob.glob('*.docx'))
    out_rows = []
    summary = defaultdict(lambda: {'total': 0, 'hr': 0})
    for d in docs:
        lab = report_label(os.path.basename(d))
        if not lab:
            continue
        fs = extract_findings(d)
        for i, f in enumerate(fs, 1):
            fid = f'{lab}-{i:03d}'
            out_rows.append([
                fid, lab, f['control'], f['req'][:200], f['check'][:500],
                f['verdict'], f['hr_hits'],
                '',  # LLM预标注_三分类 (确认高危/提示/误报)
                '',  # LLM预标注_判例
                '',  # LLM预标注_理由
                '',  # 专家终裁_三分类
                '',  # 专家_入金标准(是/否)
                '',  # 备注
            ])
            summary[lab]['total'] += 1
            if f['hr_hits']:
                summary[lab]['hr'] += 1
        print(f'{lab:10s}: 不符合/部分符合 {len(fs):3d} 条, 高危关键词命中 {sum(1 for f in fs if f["hr_hits"])} 条  <- {os.path.basename(d)}')

    out = 'report_findings.csv'
    with open(out, 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.writer(f)
        w.writerow(['不符合项ID', '报告', '控制点/层面', '测评指标要求', '核查情况-原文',
                    '判定', '高危关键词初筛',
                    'LLM预标注_三分类', 'LLM预标注_判例', 'LLM预标注_理由',
                    '专家终裁_三分类', '专家_入金标准', '备注'])
        w.writerows(out_rows)
    print(f'\n输出 {out}: 共 {len(out_rows)} 条真实不符合项')
    print('\n=== 各报告汇总 ===')
    for lab, s in summary.items():
        print(f'  {lab:10s}: 真实不符合项 {s["total"]:3d} | 高危关键词初筛 {s["hr"]:2d}')


if __name__ == '__main__':
    main()
