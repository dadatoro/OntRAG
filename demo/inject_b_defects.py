#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
B 类规则缺陷注入样本构造器（R1 / R2 / R4 / R9）
==================================================
B 类规则为确定性图结构规则（无需 LLM 复核）：
  R1  同组件跨章节矛盾   —— 同一组件在两处控制点判定相反（符合 vs 不符合）
  R2  依赖链逻辑矛盾     —— A 依赖 B，A 判"符合"但 B 判"不符合"
  R4  证据与结论不一致   —— 某项判"符合"但其证据/描述含否定表述
  R9  定级一致性约束     —— 业务信息(S)或系统服务(A)安全等级 > 整体保护等级(G)

本脚本在合成报告基础上**人工注入已知缺陷**，并产出真值台账 b_defects_manifest.csv，
供线上系统跑完后比对，计算 P/R/F1，补全论文表 6-3 的"全部 8 规则"汇总行。

设计要点：
  • 每条规则都注入【正样本】（应被检出）+【干扰负样本】（形似但不应触发，测误报）；
  • 所有内容均为虚构，不含真实被测单位信息；
  • docx 4 列表格格式与真实等保报告及 e2_gold_builder.py 解析口径一致。

用法：
    python demo/inject_b_defects.py
    # 生成 demo/b_inject_R1.docx ... R9.docx + b_inject_combined.docx + b_defects_manifest.csv

依赖：python-docx（pip install python-docx）
"""

import os
import csv

try:
    from docx import Document
    from docx.shared import Pt, RGBColor, Cm
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
except ImportError:
    print("请先安装 python-docx：pip install python-docx")
    raise

DEMO_DIR = os.path.dirname(os.path.abspath(__file__))

# ---------------------------------------------------------------------------
# 复用 create_synthetic_report 的 docx 样式工具（若存在则导入，否则内置）
# ---------------------------------------------------------------------------
def _import_helpers():
    import importlib.util
    path = os.path.join(DEMO_DIR, "create_synthetic_report.py")
    if os.path.exists(path):
        spec = importlib.util.spec_from_file_location("create_synthetic_report", path)
        mod = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(mod)
        return mod
    return None

_helpers = _import_helpers()


def shade_cell(cell, fill_hex):
    if _helpers:
        return _helpers.shade_cell(cell, fill_hex)
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    tcPr.append(shd)


def set_table_borders(table):
    if _helpers:
        return _helpers.set_table_borders(table)
    tbl = table._tbl
    tblPr = tbl.tblPr if tbl.tblPr is not None else OxmlElement("w:tblPr")
    tblBorders = OxmlElement("w:tblBorders")
    for b in ("top", "left", "bottom", "right", "insideH", "insideV"):
        e = OxmlElement(f"w:{b}")
        e.set(qn("w:val"), "single"); e.set(qn("w:sz"), "4")
        e.set(qn("w:space"), "0"); e.set(qn("w:color"), "000000")
        tblBorders.append(e)
    tblPr.append(tblBorders)
    tbl.insert(0, tblPr)


def result_color(result):
    return {
        "符合": RGBColor(0x00, 0x70, 0x00),
        "不符合": RGBColor(0xC0, 0x00, 0x00),
        "部分符合": RGBColor(0xFF, 0x7F, 0x00),
        "不适用": RGBColor(0x40, 0x40, 0x40),
    }.get(result, RGBColor(0, 0, 0))


def add_header_row(table, headers, bg="4472C4"):
    row = table.rows[0]
    for i, h in enumerate(headers):
        cell = row.cells[i]
        cell.text = h
        p = cell.paragraphs[0]
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = p.runs[0]
        run.bold = True
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        run.font.size = Pt(10)
        shade_cell(cell, bg)


HEADERS = ["检查控制点", "检查方式", "检查结果", "不符合项描述 / 证据"]
COL_WIDTHS = [Cm(5.5), Cm(3.0), Cm(2.0), Cm(7.5)]


# ===========================================================================
# 缺陷注入定义
# ---------------------------------------------------------------------------
# 每个 case 字段：
#   case_id     用例编号
#   rule        触发规则
#   polarity    pos=正样本(应检出) / neg=干扰负样本(不应触发)
#   section     所属章节
#   rows        4 列评测行 [(控制点, 方式, 结果, 描述)]
#   note        真值说明（为何应/不应触发）
# ===========================================================================

# ----- R1：同组件跨章节矛盾 -----------------------------------------------
R1_CASES = [
    {
        "case_id": "R1-pos-1", "rule": "R1", "polarity": "pos",
        "section": "第三章 设备和计算安全（R1 注入）",
        "rows": [
            ("身份鉴别——数据库服务器 DB-01（§7.3.1）", "系统配置核查", "符合",
             "数据库服务器 DB-01 已配置强口令策略（长度≥8、含复杂字符），口令策略满足要求。"),
        ],
        "note": "组件 DB-01 此处判【符合】",
    },
    {
        "case_id": "R1-pos-1b", "rule": "R1", "polarity": "pos",
        "section": "第四章 应用和数据安全（R1 注入）",
        "rows": [
            ("身份鉴别——数据库服务器 DB-01（§7.4.1）", "渗透测试", "不符合",
             "对数据库服务器 DB-01 进行口令爆破测试，发现 sa 账号使用弱口令，"
             "与第三章「DB-01 口令策略符合」的结论相互矛盾。"),
        ],
        "note": "组件 DB-01 此处判【不符合】，与 R1-pos-1 跨章节矛盾 → 应触发 R1",
    },
    {
        "case_id": "R1-neg-1", "rule": "R1", "polarity": "neg",
        "section": "第三章 设备和计算安全（R1 干扰）",
        "rows": [
            ("访问控制——应用服务器 APP-02（§7.3.2）", "系统配置核查", "符合",
             "应用服务器 APP-02 权限分配遵循最小权限原则。"),
            ("安全审计——日志服务器 LOG-03（§7.3.3）", "系统配置核查", "不符合",
             "日志服务器 LOG-03 未开启审计转发。"),
        ],
        "note": "两条涉及【不同组件】(APP-02 / LOG-03)，结果虽一符一不符但非同组件 → 不应触发 R1",
    },
]

# ----- R2：依赖链逻辑矛盾 --------------------------------------------------
R2_CASES = [
    {
        "case_id": "R2-pos-1", "rule": "R2", "polarity": "pos",
        "section": "第四章 应用和数据安全（R2 注入·依赖项A）",
        "rows": [
            ("安全审计——应用操作日志（§7.4.3）", "功能测试、配置核查", "符合",
             "应用系统操作日志功能正常，关键操作均有留痕。"
             "注：本项审计能力依赖于日志服务器 LOG-01 的集中存储与时钟同步服务。"),
        ],
        "note": "依赖项 A【符合】，且声明 depends_on 日志服务器 LOG-01",
    },
    {
        "case_id": "R2-pos-1b", "rule": "R2", "polarity": "pos",
        "section": "第三章 设备和计算安全（R2 注入·被依赖项B）",
        "rows": [
            ("被依赖基础设施——日志服务器 LOG-01（§7.3.3）", "现场核查", "不符合",
             "日志服务器 LOG-01 处于宕机状态，未对外提供集中日志存储与时钟同步服务，"
             "无法支撑上层应用审计能力。"),
        ],
        "note": "被依赖项 B【不符合】；A 依赖 B 却 A符合/B不符合 → 应触发 R2 依赖矛盾",
    },
    {
        "case_id": "R2-neg-1", "rule": "R2", "polarity": "neg",
        "section": "第二章 网络和通信安全（R2 干扰）",
        "rows": [
            ("访问控制——边界防火墙（§7.2.3）", "配置核查", "符合",
             "边界防火墙访问控制策略配置正确，依赖的策略管理平台 PM-01 运行正常。"),
            ("策略管理平台 PM-01（§7.2.x）", "现场核查", "符合",
             "策略管理平台 PM-01 运行正常，配置同步无异常。"),
        ],
        "note": "A 依赖 B，但 A符合/B也符合 → 不应触发 R2",
    },
]

# ----- R4：证据与结论不一致 -----------------------------------------------
R4_CASES = [
    {
        "case_id": "R4-pos-1", "rule": "R4", "polarity": "pos",
        "section": "第二章 网络和通信安全（R4 注入）",
        "rows": [
            ("边界防护（§7.2.2）", "配置核查、渗透测试", "符合",
             "边界防护策略总体完善；但经核查，部分高危端口（3389、445）未关闭，"
             "且 DMZ 区与内网之间缺失有效隔离，存在被横向渗透的风险。"),
        ],
        "note": "结论为【符合】，证据却含否定/风险表述(未关闭、缺失、存在风险) → 应触发 R4",
    },
    {
        "case_id": "R4-pos-2", "rule": "R4", "polarity": "pos",
        "section": "第四章 应用和数据安全（R4 注入）",
        "rows": [
            ("数据保密性（§7.4.5）", "配置核查", "符合",
             "数据传输采用 TLS 加密；但用户敏感字段在数据库中未加密存储，"
             "不满足数据保密性的全部要求。"),
        ],
        "note": "结论【符合】但证据含「未加密」「不满足」 → 应触发 R4",
    },
    {
        "case_id": "R4-neg-1", "rule": "R4", "polarity": "neg",
        "section": "第一章 物理安全（R4 干扰）",
        "rows": [
            ("物理访问控制（§7.1.1）", "现场核查", "符合",
             "机房部署门禁系统，访客需登记并由专人陪同，访问记录完整，措施有效。"),
            ("防雷击（§7.1.3）", "现场核查", "不符合",
             "机房未安装防雷接地装置，存在雷击损坏风险。"),
        ],
        "note": "第1条【符合】且证据为正面（无否定词）→ 不触发；"
                "第2条证据含否定词但结论本就是【不符合】→ R4 仅针对'符合+否定证据'，不应触发",
    },
]

# ----- R9：定级一致性约束 --------------------------------------------------
# R9 作用于系统定级（S=业务信息安全 / A=系统服务安全 / G=整体保护等级）
# 触发条件：S > G 或 A > G
R9_CASES = [
    {
        "case_id": "R9-pos-1", "rule": "R9", "polarity": "pos",
        "section": "定级信息（R9 注入·矛盾）",
        "rows": [
            ("业务信息安全保护等级 (S)", "查阅定级报告", "—", "第四级（S4）"),
            ("系统服务安全保护等级 (A)", "查阅定级报告", "—", "第三级（A3）"),
            ("整体安全保护等级 (G)", "查阅定级报告、备案证明", "—", "第三级（第三级 / G3）"),
        ],
        "note": "S4 > G3 → 定级逻辑矛盾（业务信息安全级高于整体级）→ 应触发 R9",
    },
    {
        "case_id": "R9-neg-1", "rule": "R9", "polarity": "neg",
        "section": "定级信息（R9 干扰·自洽）",
        "rows": [
            ("业务信息安全保护等级 (S)", "查阅定级报告", "—", "第三级（S3）"),
            ("系统服务安全保护等级 (A)", "查阅定级报告", "—", "第三级（A3）"),
            ("整体安全保护等级 (G)", "查阅定级报告、备案证明", "—", "第三级（G3）"),
        ],
        "note": "S3 = A3 = G3，定级自洽 → 不应触发 R9",
    },
]

ALL_RULE_CASES = {
    "R1": R1_CASES,
    "R2": R2_CASES,
    "R4": R4_CASES,
    "R9": R9_CASES,
}

RULE_TITLES = {
    "R1": "R1 同组件跨章节矛盾",
    "R2": "R2 依赖链逻辑矛盾",
    "R4": "R4 证据与结论不一致",
    "R9": "R9 定级一致性约束",
}


# ---------------------------------------------------------------------------
# docx 渲染
# ---------------------------------------------------------------------------
def render_cases_to_doc(doc, cases, doc_title):
    title = doc.add_heading(doc_title, level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    sub = doc.add_heading("（B 类规则缺陷注入样本 — 合成数据，非真实报告）", level=2)
    sub.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for r in sub.runs:
        r.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)

    doc.add_paragraph(
        "本文件为 OntRAG 规则检测评测的合成测试样本，所有系统名、组件名、IP、定级信息均为虚构。"
        "已按真值台账人工注入缺陷，用于验证 B 类（图结构）规则的检出能力。"
    )

    # 按 case 渲染（同 rule 的 pos 用例放一起，模拟真实报告里跨章节的分布）
    for c in cases:
        doc.add_heading(c["section"], level=1)
        tag = "【正样本·应检出】" if c["polarity"] == "pos" else "【干扰负样本·不应触发】"
        tagp = doc.add_paragraph()
        run = tagp.add_run(f"{c['case_id']}  {tag}  —— {c['note']}")
        run.italic = True
        run.font.size = Pt(9)
        run.font.color.rgb = (RGBColor(0x00, 0x60, 0x00) if c["polarity"] == "pos"
                              else RGBColor(0x80, 0x80, 0x80))

        rows = c["rows"]
        table = doc.add_table(rows=1 + len(rows), cols=4)
        table.style = "Table Grid"
        for row in table.rows:
            for i, cell in enumerate(row.cells):
                cell.width = COL_WIDTHS[i]
        add_header_row(table, HEADERS)

        for r_idx, (ctrl, method, result, desc) in enumerate(rows, start=1):
            row = table.rows[r_idx]
            row.cells[0].text = ctrl
            row.cells[1].text = method
            p = row.cells[2].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run(result)
            run.bold = True
            run.font.color.rgb = result_color(result)
            run.font.size = Pt(10)
            row.cells[3].text = desc if desc else "——"
            if result == "不符合":
                shade_cell(row.cells[0], "FFF2CC")
                shade_cell(row.cells[3], "FFF2CC")
            elif result == "符合" and c["polarity"] == "pos" and c["rule"] == "R4":
                # R4 注入项：符合但证据有问题，淡蓝高亮提示
                shade_cell(row.cells[3], "DEEAF6")
        set_table_borders(table)
        doc.add_paragraph()


def build_per_rule_docs():
    paths = []
    for rule, cases in ALL_RULE_CASES.items():
        doc = Document()
        render_cases_to_doc(
            doc, cases,
            f"网络安全等级保护测评报告（{RULE_TITLES[rule]} 测试样本）"
        )
        out = os.path.join(DEMO_DIR, f"b_inject_{rule}.docx")
        doc.save(out)
        paths.append(out)
        print(f"  ✓ {os.path.basename(out)}  （{len(cases)} 个用例）")
    return paths


def build_combined_doc():
    doc = Document()
    all_cases = []
    for rule in ("R1", "R2", "R4", "R9"):
        all_cases.extend(ALL_RULE_CASES[rule])
    render_cases_to_doc(
        doc, all_cases,
        "网络安全等级保护测评报告（B 类规则综合测试样本 R1/R2/R4/R9）"
    )
    out = os.path.join(DEMO_DIR, "b_inject_combined.docx")
    doc.save(out)
    print(f"  ✓ {os.path.basename(out)}  （{len(all_cases)} 个用例，全部 B 类）")
    return out


def build_manifest():
    """产出真值台账 CSV，供系统跑完后比对算 P/R/F1。"""
    out = os.path.join(DEMO_DIR, "b_defects_manifest.csv")
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow([
            "用例编号", "规则", "极性(pos应检出/neg不应触发)", "所属报告文件",
            "所属章节/定级", "控制点摘要", "注入结果", "真值说明",
        ])
        for rule, cases in ALL_RULE_CASES.items():
            for c in cases:
                report_file = f"b_inject_{rule}.docx / b_inject_combined.docx"
                ctrl_summary = "；".join(r[0] for r in c["rows"])
                results = "/".join(r[2] for r in c["rows"])
                w.writerow([
                    c["case_id"], c["rule"], c["polarity"], report_file,
                    c["section"], ctrl_summary, results, c["note"],
                ])
    print(f"  ✓ {os.path.basename(out)}  （真值台账）")
    return out


def summarize():
    print("\n" + "=" * 64)
    print("  B 类缺陷注入真值统计")
    print("=" * 64)
    total_pos = total_neg = 0
    for rule, cases in ALL_RULE_CASES.items():
        pos = sum(1 for c in cases if c["polarity"] == "pos")
        neg = sum(1 for c in cases if c["polarity"] == "neg")
        total_pos += pos
        total_neg += neg
        print(f"  {RULE_TITLES[rule]:<22}  正样本(应检出) {pos}  干扰负样本 {neg}")
    print("-" * 64)
    print(f"  合计：正样本(期望 TP) {total_pos} 组  /  干扰负样本(期望不命中) {total_neg}")
    print("=" * 64)
    print("\n  评测口径：")
    print("  • R1/R2 各由一对跨章节/依赖的用例构成 1 个'应检出缺陷'；")
    print("  • 正样本被系统命中 = TP，漏检 = FN；")
    print("  • 干扰负样本被系统命中 = FP（误报），未命中 = TN（正确）；")
    print("  • P = TP/(TP+FP)，R = TP/(TP+FN)，F1 = 2PR/(P+R)。")
    print("  • 跑完线上系统后，将检测结果与 b_defects_manifest.csv 比对填表 6-3。\n")


def main():
    print("\n🧪 B 类规则缺陷注入样本构造（R1/R2/R4/R9）\n")
    print("[1] 生成分规则样本 docx …")
    build_per_rule_docs()
    print("[2] 生成综合样本 docx …")
    build_combined_doc()
    print("[3] 生成真值台账 CSV …")
    build_manifest()
    summarize()
    print("✅ 完成。下一步：在 Mac 本机将这些 docx 注入系统、跑规则检测，")
    print("   再用 b_defects_manifest.csv 比对，得到 R1/R2/R4/R9 的 P/R/F1。\n")


if __name__ == "__main__":
    main()
