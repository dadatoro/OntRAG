#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OntRAG Demo — 端到端一键复现脚本
===================================
对 demo/synthetic_report.docx 执行完整的 OntRAG 流水线：
  Step 1  生成合成报告（若不存在）
  Step 2  从 docx 提取不符合项（模拟 e2_gold_builder 的解析逻辑）
  Step 3  关键词快筛（R3/R7/R8 A 类规则，对齐 reasoning.py 模式）
  Step 4  打印检测结果（触发规则 / 真实命中情况）

⚠️  此脚本无需 LightRAG / LLM / Ollama 即可离线运行，演示规则检测逻辑。
    若要完整体验"文档注入→知识图谱→规则检测"流水线，
    请参考 README.md → 快速复现 → Step 1。

依赖：python-docx（仅 Step 1 需要）
      pip install python-docx
"""

import os
import re
import sys
import zipfile
import json
from datetime import datetime, date

DEMO_DIR = os.path.dirname(os.path.abspath(__file__))
REPORT_PATH = os.path.join(DEMO_DIR, "synthetic_report.docx")

# ---------------------------------------------------------------------------
# 预期触发结果（用于自检）
# 格式：{规则ID: [(控制点关键词, 期望命中)]}
# ---------------------------------------------------------------------------
EXPECTED_HITS = {
    "R3": [
        "未配置不间断电源",       # HR-6.1.3.1
        "未部署防火墙",            # HR-6.3.1.1
        "网络防病毒系统",          # HR-6.4.4.1
        "未启用SSL",               # HR-6.2.3.1 (通信)
        "明文存储",                # HR-6.2.3.1 (数据)
        "未提供异地备份",          # HR-6.4.3.1
        "高危漏洞",                # HR-6.4.2.1
        "未开启安全审计日志",      # HR-6.2.2.1
    ],
    "R7": [
        "空口令",                  # HR-6.4.1.1
        "弱口令",                  # HR-6.4.1.1
    ],
    "R8": [
        "超过2年",                 # 测评超期
    ],
}

# ---------------------------------------------------------------------------
# A 类规则关键词（对齐 reasoning.py + 扩词补丁）
# ---------------------------------------------------------------------------
R3_PATTERNS = [
    # HR-6.1.3.1 备用电源
    r"未配置.{0,8}(不间断电源|UPS|ups)",
    r"无UPS|无ups",
    # HR-6.3.1.1 防火墙
    r"未部署防火墙",
    r"无防火墙|防火墙.{0,8}缺失",
    # HR-6.4.4.1 恶意代码
    r"未部署网络防病毒",
    r"恶意代码防范措施缺失",
    r"未安装防恶意代码",
    r"未安装杀毒",
    # HR-6.2.2.1 审计
    r"未开启安全审计日志",
    r"未开启审计",
    r"审计功能未开启",
    # HR-6.2.3.1 加密
    r"未启用SSL|未启用TLS|未采用加密",
    r"明文存储",
    r"明文传输",
    # HR-6.4.3.1 备份
    r"未提供.{0,8}异地备份",
    r"无本地备份|未备份",
    r"无备份",
    # HR-6.4.2.1 高危漏洞
    r"高危漏洞",
    r"高风险漏洞",
    # HR-6.4.1.2 明文（补充）
    r"明文",
]

R7_PATTERNS = [
    r"空口令",
    r"弱口令",
    r"通用口令",
]

R8_PATTERNS = [
    r"超过\d+年.{0,20}(测评|等级测评)",
    r"未按期开展等级测评",
    r"未开展测评",
    r"未进行等级测评",
]

# 否定保护（避免"不存在空口令"这类描述触发 R7）
R7_NEGATION_GUARD = re.compile(r"(不存在|已修复|已整改|不存在|符合).{0,10}(空口令|弱口令)")


# ---------------------------------------------------------------------------
# Step 1: 生成合成报告
# ---------------------------------------------------------------------------
def step1_ensure_report():
    if os.path.exists(REPORT_PATH):
        print(f"[Step 1] 合成报告已存在：{REPORT_PATH}")
        return
    print("[Step 1] 生成合成报告…")
    try:
        import importlib.util
        spec = importlib.util.spec_from_file_location(
            "create_synthetic_report",
            os.path.join(DEMO_DIR, "create_synthetic_report.py"),
        )
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        mod.build_document(REPORT_PATH)
    except Exception as e:
        print(f"  ⚠️  生成失败（{e}），请手动运行：python demo/create_synthetic_report.py")
        sys.exit(1)


# ---------------------------------------------------------------------------
# Step 2: 解析 docx 不符合项
# ---------------------------------------------------------------------------
def celltext(tc_xml: str) -> str:
    return "".join(re.findall(r"<w:t[^>]*>([^<]*)</w:t>", tc_xml)).strip()


def step2_extract_findings():
    print("[Step 2] 解析 docx 评测表格，提取不符合项…")
    findings = []
    try:
        with zipfile.ZipFile(REPORT_PATH) as z:
            xml = z.read("word/document.xml").decode("utf-8")
    except Exception as e:
        print(f"  ✗ 无法读取 docx：{e}")
        return []

    VERDICTS = {"符合", "不符合", "部分符合", "不适用"}
    for tbl in re.findall(r"<w:tbl>.*?</w:tbl>", xml, re.S):
        rows = []
        for tr in re.findall(r"<w:tr[ >].*?</w:tr>", tbl, re.S):
            cells = [celltext(tc) for tc in re.findall(r"<w:tc>.*?</w:tc>", tr, re.S)]
            rows.append(cells)
        for row in rows:
            if len(row) < 4:
                continue
            result = row[2].strip()
            desc = row[3].strip()
            if result in ("不符合", "部分符合") and desc and desc not in ("——", "—"):
                findings.append({
                    "control": row[0].strip(),
                    "method": row[1].strip(),
                    "result": result,
                    "desc": desc,
                })

    print(f"  → 找到 {len(findings)} 条不符合/部分符合项")
    return findings


# ---------------------------------------------------------------------------
# Step 3: 关键词快筛（R3/R7/R8）
# ---------------------------------------------------------------------------
def match_rules(findings):
    print("[Step 3] A 类规则快筛（R3 高危 / R7 空口令 / R8 超期）…")

    hits = {"R3": [], "R7": [], "R8": []}

    for item in findings:
        text = item["desc"] + " " + item["control"]

        # R3
        for pat in R3_PATTERNS:
            if re.search(pat, text):
                hits["R3"].append({"rule": "R3", "pattern": pat, **item})
                break

        # R7（带否定保护）
        if not R7_NEGATION_GUARD.search(text):
            for pat in R7_PATTERNS:
                if re.search(pat, text):
                    hits["R7"].append({"rule": "R7", "pattern": pat, **item})
                    break

        # R8
        for pat in R8_PATTERNS:
            if re.search(pat, text):
                hits["R8"].append({"rule": "R8", "pattern": pat, **item})
                break

    return hits


# ---------------------------------------------------------------------------
# Step 4: 打印报告
# ---------------------------------------------------------------------------
def step4_report(hits, findings):
    print("\n" + "=" * 68)
    print("  OntRAG Demo — 规则检测结果")
    print("=" * 68)
    print(f"  检测时间  ：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"  报告文件  ：{os.path.basename(REPORT_PATH)}")
    print(f"  不符合项  ：{len(findings)} 条")
    print(f"  快筛阶段  ：R3={len(hits['R3'])} 命中  R7={len(hits['R7'])} 命中  R8={len(hits['R8'])} 命中")
    print("=" * 68)

    for rule, rule_hits in hits.items():
        if not rule_hits:
            continue
        rule_names = {
            "R3": "高风险判例触发（A类）",
            "R7": "空口令/弱口令高危（A类）",
            "R8": "测评超期（A类）",
        }
        print(f"\n▶ {rule} — {rule_names.get(rule, rule)}")
        for i, h in enumerate(rule_hits, 1):
            print(f"  [{i}] 控制点：{h['control'][:50]}")
            print(f"      匹配模式：{h['pattern']}")
            print(f"      描述摘要：{h['desc'][:80]}{'…' if len(h['desc'])>80 else ''}")

    # 自检
    print("\n" + "-" * 68)
    print("  自检（与预期命中对比）")
    print("-" * 68)
    all_ok = True
    for rule, keywords in EXPECTED_HITS.items():
        hit_descs = " ".join(h["desc"] for h in hits[rule])
        for kw in keywords:
            found = kw in hit_descs
            status = "✓" if found else "✗ 未命中"
            if not found:
                all_ok = False
            print(f"  {rule} | {'✓' if found else '✗'} | {kw}")
    print()
    if all_ok:
        print("  ✅ 所有预期命中项均已触发，规则检测引擎工作正常。")
    else:
        print("  ⚠️  部分预期命中项未触发，请检查关键词配置或报告内容。")

    print("\n" + "=" * 68)
    print("  说明：")
    print("  • 以上为快筛阶段结果（图模式匹配 + 关键词）。")
    print("  • 生产环境中，R3 快筛结果会送入 LLM 复核层，区分误报。")
    print("  • 本 demo 无需 LightRAG/LLM 即可离线运行，展示规则逻辑。")
    print("  • 完整流水线请参考 README.md → 快速复现。")
    print("=" * 68 + "\n")


# ---------------------------------------------------------------------------
# 主入口
# ---------------------------------------------------------------------------
def main():
    print("\n🔍 OntRAG Demo — 合成报告端到端规则检测\n")
    step1_ensure_report()
    findings = step2_extract_findings()
    if not findings:
        print("⚠️  未提取到不符合项，退出。")
        return
    hits = match_rules(findings)
    step4_report(hits, findings)


if __name__ == "__main__":
    main()
