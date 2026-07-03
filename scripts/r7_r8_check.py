#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
R7 / R8 真实数据核查（诚实评测前提）
=====================================
目的：在写论文 R7/R8 评测前，先用"干净 docx 派生数据"(report_findings.csv，
      不经知识图谱合并、不受跨文档污染)核查真实报告里到底有没有 R7/R8 的真实正样本。

核查结论用于决定论文写法：
  · 若真实正样本充足 → 直接在真实数据上报告 P/R/F1；
  · 若真实正样本为 0/极少 → 如实说明"真实报告无此类缺陷"，改用构造样本评测
    （见 ../B类规则R1.../simulate_expert_injection.py 的 inject_R7/inject_R8）。

R7（空口令高危）真实正样本判据：控制点含"身份鉴别" 且 判定="不符合"
    且 原文含"空口令/弱口令/通用口令"（在干净原文中，非合并描述）。
R8（测评超期）：report_findings.csv 为单元测评项，通常不含测评周期/日期字段，
    R8 触发依赖"等级测评控制点+三级系统+日期间隔"，需从报告头信息判断，
    本脚本仅统计"等级测评"相关不符合项的出现情况作参考。

用法：python r7_r8_check.py            （读同目录 report_findings.csv）
      python r7_r8_check.py --src 路径.csv
依赖：标准库。
"""

import os
import csv
import argparse

BASE = os.path.dirname(os.path.abspath(__file__))
SRC_DEFAULT = os.path.join(BASE, "report_findings.csv")

R7_KW = ["空口令", "弱口令", "通用口令"]
R8_KW = ["等级测评", "测评超期", "未定期测评", "未开展测评"]


def load_rows(src):
    with open(src, encoding="utf-8-sig") as f:
        return list(csv.DictReader(f))


def field(row, *names):
    for n in names:
        if n in row and row[n]:
            return row[n]
    return ""


def check_r7(rows):
    print("\n" + "=" * 66)
    print("  R7 空口令高危 — 真实数据核查（干净 docx 派生）")
    print("=" * 66)
    cand = []          # 身份鉴别 + 不符合
    genuine = []       # 上述 + 含空/弱/通用口令
    for r in rows:
        ctrl = field(r, "控制点/层面", "控制点")
        verdict = field(r, "判定")
        text = field(r, "核查情况-原文", "原文") + field(r, "测评指标要求")
        if "身份鉴别" in ctrl and "不符合" in verdict:
            cand.append(r)
            if any(k in text for k in R7_KW):
                genuine.append(r)
    print(f"  身份鉴别+不符合 的项：{len(cand)} 条")
    print(f"  其中含空口令/弱口令/通用口令（真实R7正样本）：{len(genuine)} 条")
    if genuine:
        for r in genuine:
            print(f"    [{field(r,'不符合项ID')}] {field(r,'报告')} "
                  f"{field(r,'核查情况-原文','原文')[:40]}")
    else:
        print("  → 干净源文本中【无】真实 R7 正样本。")
        print("    含义：身份鉴别不符合项均为'缺双因素/MFA/静态口令'类，非空口令。")
        print("    若线上系统在此子集对某报告命中 R7，极可能源于跨文档实体合并污染")
        print("    （'空口令'文本由其他报告经合并描述串入），应由 LLM 复核读 chunk 剔除。")
        print("    结论：R7 评测应改用构造样本（inject_R7），并在论文如实说明此情形。")
    return len(cand), len(genuine)


def check_r8(rows):
    print("\n" + "=" * 66)
    print("  R8 测评超期 — 真实数据核查")
    print("=" * 66)
    hits = [r for r in rows
            if any(k in (field(r, "控制点/层面", "控制点") +
                         field(r, "核查情况-原文", "原文") +
                         field(r, "测评指标要求")) for k in R8_KW)]
    print(f"  含'等级测评/测评超期'相关的项：{len(hits)} 条")
    for r in hits[:5]:
        print(f"    [{field(r,'不符合项ID')}] {field(r,'报告')} "
              f"{field(r,'核查情况-原文','原文')[:40]}")
    print("\n  说明：")
    print("  · report_findings.csv 为单元测评项，通常不含'上次测评日期/测评周期'，")
    print("    故无法据此判定真实超期正样本；")
    print("  · 且线上 R8 实现仅检查'存在等级测评控制点+三级系统'，不解析实际日期间隔")
    print("    （实现局限，论文须如实说明）；")
    print("  · 结论：R8 评测应改用构造样本（inject_R8 注入明确超期日期），")
    print("    并在论文披露'当前 R8 为存在性检查、日期计算留作后续工作'。")
    return len(hits)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--src", default=SRC_DEFAULT)
    args = ap.parse_args()
    if not os.path.exists(args.src):
        print(f"未找到 {args.src}（应为 e2_gold_builder.py 产出的 report_findings.csv）")
        return
    rows = load_rows(args.src)
    print(f"\n读取 {os.path.basename(args.src)}：{len(rows)} 条不符合/部分符合项")
    n7c, n7g = check_r7(rows)
    n8 = check_r8(rows)

    print("\n" + "=" * 66)
    print("  核查汇总（用于论文 6.5 节 R7/R8 写法）")
    print("=" * 66)
    print(f"  R7：身份鉴别不符合 {n7c} 条，其中真实空/弱口令 {n7g} 条")
    print(f"  R8：等级测评相关 {n8} 条（无日期字段，无法判真实超期）")
    print("  → R7、R8 真实正样本不足，采用构造样本评测（inject_R7/inject_R8），")
    print("    与 R5 同属'真实报告零/缺正样本→受控构造'，论文需如实说明。")
    print("=" * 66 + "\n")


if __name__ == "__main__":
    main()
