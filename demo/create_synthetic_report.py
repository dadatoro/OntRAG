#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
合成示例报告生成器
===================
生成一份完全虚构的等保 2.0 测评报告 docx，用于 OntRAG demo 端到端复现。

⚠️ 本脚本生成的报告**不含任何真实被测单位信息**，所有系统名称、IP 地址、
组织名称均为虚构。测评不符合项条目参考公网安〔2025〕2391 号判例结构人工构造，
用于验证规则检测引擎的可复现性，不代表任何真实系统的安全状况。

用法：
    python demo/create_synthetic_report.py
    # 生成 demo/synthetic_report.docx
"""

import os

try:
    from docx import Document
    from docx.shared import Pt, RGBColor, Cm
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    from docx.oxml.ns import qn
    from docx.oxml import OxmlElement
except ImportError:
    print("请先安装 python-docx：pip install python-docx")
    raise

# ---------------------------------------------------------------------------
# 报告元数据（全部虚构）
# ---------------------------------------------------------------------------
REPORT_META = {
    "被测单位": "某市智慧城市运营有限公司（虚构）",
    "被测系统": "智慧城市综合管理平台 v2.1（虚构）",
    "测评机构": "示例网络安全测评中心（虚构）",
    "测评时间": "2023年10月",
    "保护级别": "第三级",
    "报告编号": "DEMO-2023-001",
}

# ---------------------------------------------------------------------------
# 构造评测表数据
# 4列格式：检查项 | 检查方式 | 检查结果 | 说明/不符合项描述
# （与真实等保报告表格口径一致，供 e2_gold_builder.py 解析）
# ---------------------------------------------------------------------------

# 格式：(章节控制点, 检查方式, 结果, 不符合项描述)
# 结果取值：符合 / 不符合 / 部分符合 / 不适用
# 不符合项描述有空代表"无"

ASSESSMENT_TABLES = [
    # -----------------------------------------------------------------------
    # 第一章：物理安全
    # -----------------------------------------------------------------------
    {
        "section": "第一章 物理安全",
        "rows": [
            ("物理访问控制（GB/T 22239-2019 §7.1.1）",
             "现场核查、查阅文档",
             "符合",
             "机房部署门禁系统，访客需登记并由专人陪同。"),
            ("防盗窃和防破坏（§7.1.2）",
             "现场核查",
             "符合",
             "机房设置防盗报警装置，关键设备已固定并贴封条。"),
            ("防雷击（§7.1.3）",
             "现场核查、查阅验收报告",
             "不符合",
             "机房未安装防雷接地装置，无防雷验收报告，不满足等保三级要求。"),  # 普通不符合项
            ("电力供应（§7.1.4）",
             "现场核查",
             "不符合",
             "机房未配置不间断电源（UPS），市电中断将导致系统立即停机，存在数据丢失风险。"),  # 高危：HR-6.1.3.1
            ("电磁防护（§7.1.5）",
             "现场核查",
             "不适用",
             ""),
        ],
    },
    # -----------------------------------------------------------------------
    # 第二章：网络安全
    # -----------------------------------------------------------------------
    {
        "section": "第二章 网络和通信安全",
        "rows": [
            ("网络架构（§7.2.1）",
             "查阅网络拓扑图、访谈",
             "部分符合",
             "已划分安全区域，但互联网接入区与核心业务区之间仅部署单台防火墙，缺少冗余部署。"),
            ("边界防护（§7.2.2）",
             "现场核查、设备配置核查",
             "不符合",
             "核心交换机与互联网之间未部署防火墙设备，边界防护措施缺失，存在未授权访问风险。"),  # 高危：HR-6.3.1.1
            ("访问控制（§7.2.3）",
             "设备配置核查",
             "符合",
             "防火墙已配置访问控制策略，默认拒绝，按需开放。"),
            ("入侵防范（§7.2.4）",
             "现场核查",
             "不符合",
             "未部署入侵检测/防御系统（IDS/IPS），无法发现并阻断已知攻击行为。"),
            ("恶意代码和垃圾邮件防范（§7.2.5）",
             "设备核查、文档查阅",
             "不符合",
             "服务器区未部署网络防病毒系统，终端侧未统一推送防恶意代码软件，恶意代码防范措施缺失。"),  # 高危：HR-6.4.4.1
            ("安全审计（§7.2.6）",
             "设备配置核查",
             "不符合",
             "核心网络设备（路由器、核心交换机）未开启安全审计日志，无法对网络行为进行事后追溯。"),  # 高危：HR-6.2.2.1
            ("通信传输加密（§7.2.7）",
             "抓包测试、配置核查",
             "不符合",
             "系统与移动客户端之间的通信未启用SSL/TLS加密，用户认证凭据明文传输，存在被窃听风险。"),  # 高危：HR-6.2.3.1
        ],
    },
    # -----------------------------------------------------------------------
    # 第三章：主机安全
    # -----------------------------------------------------------------------
    {
        "section": "第三章 设备和计算安全",
        "rows": [
            ("身份鉴别（§7.3.1）",
             "系统账号核查",
             "不符合",
             "经核查，服务器 192.168.10.5 存在 admin 账号口令为空（空口令），"
             "192.168.10.8 存在 root 账号使用弱口令「123456」。"
             "上述情况不满足等保三级关于口令复杂度的要求。"),  # 高危：HR-6.4.1.1（R7触发项）
            ("访问控制（§7.3.2）",
             "系统配置核查",
             "部分符合",
             "权限分配基本合理，但部分业务账号具有不必要的管理员权限，未遵循最小权限原则。"),
            ("安全审计（§7.3.3）",
             "系统配置核查",
             "不符合",
             "数据库服务器未开启审计功能，无法记录对敏感数据的访问和操作行为。"),
            ("入侵防范（§7.3.4）",
             "漏洞扫描报告",
             "不符合",
             "漏洞扫描结果显示，业务服务器存在2个高危漏洞（CVE-2023-XXXX，CVSS≥9.0），"
             "未及时修补，存在被远程利用的风险。"),  # 高危：HR-6.4.2.1
            ("恶意代码防范（§7.3.5）",
             "现场核查",
             "不符合",
             "服务器未安装防恶意代码软件，无法防范病毒、木马等恶意程序的入侵和传播。"),
            ("可信验证（§7.3.6）",
             "现场核查",
             "不适用",
             ""),
        ],
    },
    # -----------------------------------------------------------------------
    # 第四章：应用和数据安全
    # -----------------------------------------------------------------------
    {
        "section": "第四章 应用和数据安全",
        "rows": [
            ("身份鉴别（§7.4.1）",
             "功能测试",
             "部分符合",
             "系统已实现用户名/口令登录，但未实现多因素鉴别，高权限操作缺少二次确认。"),
            ("访问控制（§7.4.2）",
             "功能测试",
             "符合",
             "系统基于角色进行访问控制，功能权限与角色对应关系清晰，测试未发现越权访问。"),
            ("安全审计（§7.4.3）",
             "配置核查、日志查阅",
             "不符合",
             "应用系统未开启操作日志，用户的关键操作（修改数据、删除记录等）无留痕，"
             "不满足安全审计要求。"),
            ("数据完整性（§7.4.4）",
             "配置核查",
             "符合",
             "数据库采用完整性约束，关键数据传输使用哈希校验。"),
            ("数据保密性（§7.4.5）",
             "配置核查",
             "不符合",
             "用户个人信息（手机号、身份证号）在数据库中明文存储，未采用加密保护措施。"),  # 高危：HR-6.2.3.1
            ("数据备份恢复（§7.4.6）",
             "文档查阅、现场核查",
             "不符合",
             "系统未提供异地备份机制，仅在本地单台存储设备上进行备份，"
             "发生重大灾难时无法恢复数据，不满足等保三级对数据备份的要求。"),  # 高危：HR-6.4.3.1
            ("剩余信息保护（§7.4.7）",
             "测试",
             "部分符合",
             "退出登录后 session 未立即失效，存在会话劫持风险。"),
        ],
    },
    # -----------------------------------------------------------------------
    # 第五章：安全管理制度
    # -----------------------------------------------------------------------
    {
        "section": "第五章 安全管理制度",
        "rows": [
            ("安全策略（§8.1.1）",
             "文档查阅",
             "符合",
             "已制定信息安全总体策略，明确安全目标和管理范围。"),
            ("管理制度（§8.1.2）",
             "文档查阅",
             "部分符合",
             "制度体系基本完整，但部分制度更新不及时，未覆盖云计算、移动接入场景。"),
            ("制定和发布（§8.1.3）",
             "文档查阅、访谈",
             "符合",
             "制度经过评审并正式发布，有签发记录。"),
            ("评审和修订（§8.1.4）",
             "文档查阅",
             "不符合",
             "近3年未对安全管理制度进行系统性评审修订，与当前系统现状存在偏差。"),
        ],
    },
    # -----------------------------------------------------------------------
    # 第六章：安全管理机构
    # -----------------------------------------------------------------------
    {
        "section": "第六章 安全管理机构",
        "rows": [
            ("岗位设置（§8.2.1）",
             "文档查阅、访谈",
             "符合",
             "已设置安全主管、系统管理员、安全审计员等岗位，职责划分清晰。"),
            ("人员配备（§8.2.2）",
             "访谈",
             "部分符合",
             "安全专岗人员1名，兼职2名，但专职安全审计人员缺失，无法做到岗位制衡。"),
            ("授权和审批（§8.2.3）",
             "文档查阅",
             "符合",
             "重要操作有审批流程，记录完整。"),
            ("沟通和合作（§8.2.4）",
             "访谈",
             "不适用",
             ""),
            ("审核和检查（§8.2.5）",
             "文档查阅",
             "不符合",
             "未开展年度安全自查，亦未委托第三方机构对安全状况进行定期检查。"),
        ],
    },
    # -----------------------------------------------------------------------
    # 第七章：安全建设管理（含测评超期，触发 R8）
    # -----------------------------------------------------------------------
    {
        "section": "第七章 安全建设管理",
        "rows": [
            ("定级和备案（§8.3.1）",
             "文档查阅",
             "符合",
             "系统已完成三级定级备案，备案号：[示例]。"),
            ("安全方案设计（§8.3.2）",
             "文档查阅",
             "部分符合",
             "建设方案存在，但未充分考虑等保三级的边界防护要求。"),
            ("安全产品采购和使用（§8.3.3）",
             "文档查阅",
             "符合",
             "采购的安全产品具备相应资质证书。"),
            ("自行软件开发（§8.3.4）",
             "文档查阅、代码审查",
             "不符合",
             "自行开发代码未进行安全测试，未执行代码审计流程，存在引入安全漏洞的风险。"),
            ("等级测评（§8.3.5）",
             "文档查阅",
             "不符合",
             "系统最近一次等级测评时间为2021年6月，距今已超过2年，"
             "超过等保三级要求的每年至少开展一次测评的规定，未按期开展等级测评。"),  # 高危：R8（测评超期）
            ("服务供应商选择（§8.3.6）",
             "文档查阅",
             "符合",
             ""),
        ],
    },
]

# ---------------------------------------------------------------------------
# 文档生成
# ---------------------------------------------------------------------------

def set_table_borders(table):
    """为表格所有单元格添加细边框。"""
    tbl = table._tbl
    tblPr = tbl.tblPr if tbl.tblPr is not None else OxmlElement("w:tblPr")
    tblBorders = OxmlElement("w:tblBorders")
    for border_name in ("top", "left", "bottom", "right", "insideH", "insideV"):
        border = OxmlElement(f"w:{border_name}")
        border.set(qn("w:val"), "single")
        border.set(qn("w:sz"), "4")
        border.set(qn("w:space"), "0")
        border.set(qn("w:color"), "000000")
        tblBorders.append(border)
    tblPr.append(tblBorders)
    tbl.insert(0, tblPr)


def shade_cell(cell, fill_hex):
    tc = cell._tc
    tcPr = tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    tcPr.append(shd)


def add_header_row(table, headers, bg="4472C4"):
    row = table.rows[0]
    for i, h in enumerate(headers):
        cell = row.cells[i]
        cell.text = h
        para = cell.paragraphs[0]
        para.alignment = WD_ALIGN_PARAGRAPH.CENTER
        run = para.runs[0]
        run.bold = True
        run.font.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        run.font.size = Pt(10)
        shade_cell(cell, bg)


def result_color(result: str):
    """返回结果文字颜色 RGB。"""
    return {
        "符合": RGBColor(0x00, 0x70, 0x00),
        "不符合": RGBColor(0xC0, 0x00, 0x00),
        "部分符合": RGBColor(0xFF, 0x7F, 0x00),
        "不适用": RGBColor(0x40, 0x40, 0x40),
    }.get(result, RGBColor(0, 0, 0))


def build_document(output_path: str):
    doc = Document()

    # --- 页面边距 ---
    section = doc.sections[0]
    section.left_margin = Cm(2.5)
    section.right_margin = Cm(2.5)
    section.top_margin = Cm(2.5)
    section.bottom_margin = Cm(2.0)

    # --- 封面 ---
    title = doc.add_heading("网络安全等级保护测评报告", level=0)
    title.alignment = WD_ALIGN_PARAGRAPH.CENTER

    subtitle = doc.add_heading("（合成示例——非真实数据）", level=2)
    subtitle.alignment = WD_ALIGN_PARAGRAPH.CENTER
    for run in subtitle.runs:
        run.font.color.rgb = RGBColor(0xC0, 0x00, 0x00)

    doc.add_paragraph()
    meta_table = doc.add_table(rows=len(REPORT_META), cols=2)
    meta_table.style = "Table Grid"
    for i, (k, v) in enumerate(REPORT_META.items()):
        meta_table.rows[i].cells[0].text = k
        meta_table.rows[i].cells[1].text = v
        meta_table.rows[i].cells[0].paragraphs[0].runs[0].bold = True

    doc.add_page_break()

    # --- 免责声明 ---
    doc.add_heading("免责声明", level=1)
    disc = doc.add_paragraph(
        "本报告为 OntRAG 框架的 demo 复现用合成示例，**不含任何真实被测单位信息**。"
        "所有系统名称、组织名称、IP 地址、漏洞编号均为虚构或已脱敏。"
        "不符合项条目参考 GB/T 22239-2019 和公网安〔2025〕2391 号判例结构人工构造，"
        "仅用于验证 OntRAG 规则检测引擎的端到端可复现性，"
        "不代表任何真实系统的安全状况，不得用于任何商业或安全评估目的。"
    )

    doc.add_page_break()

    # --- 目录占位 ---
    doc.add_heading("目录", level=1)
    for section_data in ASSESSMENT_TABLES:
        doc.add_paragraph(section_data["section"], style="List Number")
    doc.add_page_break()

    # --- 正文 ---
    HEADERS = ["检查控制点", "检查方式", "检查结果", "不符合项描述（如有）"]
    COL_WIDTHS = [Cm(6.0), Cm(3.5), Cm(2.0), Cm(7.0)]

    for section_data in ASSESSMENT_TABLES:
        doc.add_heading(section_data["section"], level=1)
        rows_data = section_data["rows"]

        table = doc.add_table(rows=1 + len(rows_data), cols=4)
        table.style = "Table Grid"
        # 列宽
        for row in table.rows:
            for i, cell in enumerate(row.cells):
                cell.width = COL_WIDTHS[i]

        add_header_row(table, HEADERS)

        for r_idx, (ctrl, method, result, desc) in enumerate(rows_data, start=1):
            row = table.rows[r_idx]
            row.cells[0].text = ctrl
            row.cells[1].text = method
            # 结果列
            p = row.cells[2].paragraphs[0]
            p.alignment = WD_ALIGN_PARAGRAPH.CENTER
            run = p.add_run(result)
            run.bold = True
            run.font.color.rgb = result_color(result)
            run.font.size = Pt(10)
            # 描述列
            row.cells[3].text = desc if desc else "——"
            # 行底纹：不符合项淡红
            if result == "不符合":
                shade_cell(row.cells[0], "FFF2CC")
                shade_cell(row.cells[3], "FFF2CC")

        set_table_borders(table)
        doc.add_paragraph()  # 表后空行

    # --- 汇总 ---
    doc.add_page_break()
    doc.add_heading("不符合项汇总", level=1)

    non_comply = []
    for sec in ASSESSMENT_TABLES:
        for ctrl, method, result, desc in sec["rows"]:
            if result in ("不符合", "部分符合") and desc:
                non_comply.append((sec["section"], ctrl, result, desc))

    summary = doc.add_table(rows=1 + len(non_comply), cols=4)
    summary.style = "Table Grid"
    add_header_row(summary, ["所属章节", "控制点", "结果", "问题摘要"], bg="C00000")

    for i, (sec, ctrl, result, desc) in enumerate(non_comply, start=1):
        summary.rows[i].cells[0].text = sec
        summary.rows[i].cells[1].text = ctrl
        summary.rows[i].cells[2].text = result
        summary.rows[i].cells[3].text = desc[:80] + ("…" if len(desc) > 80 else "")

    set_table_borders(summary)

    # --- 结尾 ---
    doc.add_page_break()
    doc.add_heading("附：OntRAG 预期触发规则说明", level=1)
    doc.add_paragraph(
        "本合成报告设计了以下高危触发项，供验证 OntRAG 规则检测引擎：\n"
        "• R3（高风险判例触发）：未配置UPS（HR-6.1.3.1）、未部署防火墙（HR-6.3.1.1）、"
        "   网络防病毒缺失（HR-6.4.4.1）、未启用SSL/TLS（HR-6.2.3.1）、"
        "   用户信息明文存储（HR-6.2.3.1）、未提供异地备份（HR-6.4.3.1）、"
        "   高危漏洞未修补（HR-6.4.2.1）、审计日志未开启（HR-6.2.2.1）\n"
        "• R7（空口令/弱口令高危）：192.168.10.5 admin 空口令、"
        "   192.168.10.8 root 弱口令「123456」\n"
        "• R8（测评超期）：最近测评为 2021年6月，已超 2 年\n"
        "• R1/R2/R4/R9 场景本示例未注入，如需 B 类规则测试请参考缺陷注入指南。"
    )

    doc.save(output_path)
    print(f"✅ 合成报告已生成：{output_path}")
    print(f"   共 {len(ASSESSMENT_TABLES)} 个评测章节")
    total_rows = sum(len(s["rows"]) for s in ASSESSMENT_TABLES)
    non_comply_cnt = sum(
        1 for s in ASSESSMENT_TABLES for _, _, r, d in s["rows"]
        if r in ("不符合", "部分符合") and d
    )
    print(f"   检查控制点共 {total_rows} 条，不符合/部分符合 {non_comply_cnt} 条")


if __name__ == "__main__":
    out_dir = os.path.dirname(os.path.abspath(__file__))
    output_path = os.path.join(out_dir, "synthetic_report.docx")
    build_document(output_path)
