#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E2 金标准 LLM 预标注（A 类 / R3 高危判例三分类）
================================================
对 report_findings.csv 的每条真实不符合项，给出"确认高危/提示/误报/非高危"预标注
+ 对应公网安[2025]2391 判例编号 + 一句理由。**预标注 = LLM 草稿，最终由专家复核终裁。**

判定口径（保守）：
  确认高危 = 不符合项明确构成 13 类高危判例之一（已确认问题，非"要求/检查方法"描述、非否定缺席）
  提示     = 沾边但程度不足/边界（如部分网段、完整性而非保密性、备份缺恢复测试）
  误报     = 关键词出现在否定/缺席语境（"不存在空口令""无空口令用户"）或纯属正常
  非高危   = 不属于 13 类判例的常规不符合项（可信验证缺失、未定期更换口令、未重命名默认账户、双因素缺失…）

否定语境护栏：含"不存在/无/没有 + 空口令/弱口令"→ 该口令项判为非高危/误报。
"""
import csv, re

NEG_PWD = ['不存在空口令', '无空口令', '没有空口令', '不存在弱口令', '无弱口令', '不存在口令为空']

def annotate(req, check):
    t = req + ' ' + check
    low = t

    # ---------- 误报：口令否定缺席 ----------
    if any(n in low for n in NEG_PWD):
        # 但若同句另有真问题（未定期更换），归非高危（非13类），不是高危
        return ('误报', 'HR-6.4.1.1', '“不存在/无空口令用户”为正向结论，空口令关键词属否定缺席语境，非高危')

    # ---------- 确认高危 ----------
    # 明文/未加密 传输鉴别信息或重要数据保密性
    if ('明文' in check or '未加密' in check) and ('传输' in t or '远程' in t or '通信' in t or 'HTTP' in check):
        if '保密' in t or '鉴别信息' in t or '明文' in check or '未加密通信' in check:
            return ('确认高危', 'HR-6.4.1.2', '鉴别信息/重要数据明文或未加密传输，构成传输保密性高危判例')
    # 恶意代码防范完全缺失（关键节点/网络层未部署）
    if ('恶意代码' in t or '防病毒' in t or '病毒' in check) and re.search(r'未(能)?(部署|配置|对|在).*(恶意代码|防病毒|病毒)', check) and '检测和清除' in req:
        return ('确认高危', 'HR-6.4.4.1', '关键网络节点恶意代码防护缺失，构成恶意代码防范高危判例')
    # 存在空/弱口令（正向存在，且无否定护栏，前面已过滤否定）
    if re.search(r'(存在|发现|使用).{0,6}(空口令|弱口令|通用口令)', check) or '空口令账户' in check:
        return ('确认高危', 'HR-6.4.1.1', '确认存在空口令/弱口令/通用口令，构成口令高危判例')

    # ---------- 提示（边界，待专家） ----------
    # 传输/存储未采用密码或校验技术（完整性，或部分网段）
    if re.search(r'未(采用|配置|启用).*(密码|校验|加密|SSL|散列)', check) or '未配置SSL' in check or '未启用SSL' in check:
        if '传输' in t or '存储' in t or '完整性' in t or '保密性' in t:
            return ('提示', 'HR-6.2.3.1', '重要数据传输/存储未采用密码或校验技术（多为完整性或部分网段），程度待专家定高危与否')
    # 重要数据无本地/异地备份（区别于“有备份未恢复测试”）
    if re.search(r'未(提供|实现|采取|本地保存|进行).*(备份|异地)', check) and '恢复测试' not in check:
        return ('提示', 'HR-6.4.3.1', '重要数据缺本地/异地备份，是否达高危判例阈值待专家定')
    # 安全审计功能未开启/缺失（区别于“部分未覆盖”）
    if '审计' in req and re.search(r'(未启用|未开启|没能开启|未配置.*审核规则)', check):
        return ('提示', 'HR-6.2.2.1', '安全审计功能开启不完整，是否构成“审计功能未开启”高危待专家定')
    # 高危漏洞/上线前未检测
    if '漏洞' in check or ('上线前' in t and ('安全性' in t or '恶意代码' in t)):
        return ('提示', 'HR-6.4.2.1', '漏洞管理/上线前检测缺失，是否存在已确认高危漏洞待专家定')

    # ---------- 非高危（常规不符合项，非13类判例） ----------
    return ('非高危', '', '常规不符合项，不属于13类高危判例（如可信验证/未定期更换口令/默认账户未重命名/双因素缺失/恢复测试等）')


def main():
    rows = list(csv.DictReader(open('report_findings.csv', encoding='utf-8-sig')))
    out = []
    from collections import Counter
    dist = Counter(); hr_conf = []
    for r in rows:
        label, hr, reason = annotate(r['测评指标要求'], r['核查情况-原文'])
        r['LLM预标注_三分类'] = label
        r['LLM预标注_判例'] = hr
        r['LLM预标注_理由'] = reason
        dist[label] += 1
        if label == '确认高危':
            hr_conf.append(r)
        out.append(r)
    cols = ['不符合项ID', '报告', '控制点/层面', '测评指标要求', '核查情况-原文', '判定',
            '高危关键词初筛', 'LLM预标注_三分类', 'LLM预标注_判例', 'LLM预标注_理由',
            '专家终裁_三分类', '专家_入金标准', '备注']
    with open('gold_A_draft.csv', 'w', newline='', encoding='utf-8-sig') as f:
        w = csv.DictWriter(f, fieldnames=cols, extrasaction='ignore')
        w.writeheader(); w.writerows(out)
    print('预标注分布:', dict(dist))
    print(f'\n=== 确认高危 {len(hr_conf)} 条（专家优先复核 = R3 金标准正样本草稿） ===')
    for r in hr_conf:
        print(f"[{r['不符合项ID']}] {r['LLM预标注_判例']} {r['判定']}")
        print(f"    {r['核查情况-原文'][:95]}")
    print('\n输出 gold_A_draft.csv')


if __name__ == '__main__':
    main()
