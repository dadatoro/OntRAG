#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
B 类规则缺陷注入 —— 模拟专家操作（R1 / R2 / R4 / R9）
======================================================
在 8 份真实母本测评报告上自动注入"缺陷已知"的受控样本，替代/加速人工注入。
方法学依据：变异测试（mutation testing），见《B类规则缺陷注入操作手册.md》第一节。

⚠️ 数据合规：母本报告涉及被测单位敏感信息，本脚本及其产出的 `_原始.docx`、
   `_注入v1.docx` **均留在本地，不进入公开仓库**；仅缺陷台账 CSV（不含原文片段）
   与本脚本（算法逻辑）可公开。

注入策略（对 4 列明细测评表：安全控制点|测评指标|结果记录|符合程度）：
  R1 同组件跨章节矛盾：同一"测评指标"在两张表均判"符合"，翻转其一为"不符合"
                       （并为翻转项补一句否定证据，使该行自洽，矛盾仅存于跨表判定）
  R2 依赖链逻辑矛盾  ：同表内 A(安全审计)依赖 B(访问控制/身份鉴别)，
                       保持 A"符合"，将 B 翻转为"不符合"
  R4 证据与结论不一致：某"符合"行的"结果记录"追加否定表述，但判定仍保持"符合"
  R9 定级一致性      ：在报告定级处注入 S>G 的定级声明（业务信息安全级高于整体级）

每处注入"最小改动"并即时记入台账，原始内容（原值→改值）全程留痕、可复现、可回溯。

输出（与母本同目录）：
  <母本名>_原始.docx        注入前快照
  <母本名>_注入v1.docx      注入后版本
  B类缺陷台账.csv           全部缺陷（操作手册第四节字段）
  B类系统结果_填写模板.csv   供系统跑完后填写命中情况

用法：
  python simulate_expert_injection.py            # 按内置排期注入全部 8 份
  python simulate_expert_injection.py --only <母本关键词>   # 只处理文件名含该串的母本
依赖：python-docx
"""

import os
import csv
import sys
import shutil
import argparse
from datetime import date

try:
    from docx import Document
except ImportError:
    print("请先安装 python-docx：pip install python-docx")
    raise

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
MOTHER_DIR = os.path.join(BASE_DIR, "8份母本")
TODAY = date.today().isoformat()
INJECTOR = "自动注入(模拟专家)"

# ---------------------------------------------------------------------------
# 注入排期（对齐《规则9改8全文清单_及注入排期更新.md》，删 R6）
#   文件名关键词 -> {"role":..., "plan":[(规则,目标处数), ...]}
#   注：R5（高危影响结论）虽属A类高危判定，但其触发需"高危不符合项+整体结论符合"的
#       结构化构造，与B类同为受控注入，故一并在此注入，供补全表6-3的R5评测。
# ---------------------------------------------------------------------------
ROLE_PLAN = {
    "<母本1关键词>": {"role": "母本1", "plan": [("R1", 8)]},
    "<母本2关键词>": {"role": "母本2", "plan": [("R2", 6)]},
    "<母本3关键词>": {"role": "母本3", "plan": [("R4", 8)]},
    "<母本4关键词>": {"role": "母本4", "plan": [("R9", 1), ("R5", 1), ("R7", 1), ("R8", 1)]},  # 定级+高危结论+空口令+超期
    "<母本5关键词>": {"role": "母本5", "plan": [("R1", 2), ("R2", 2), ("R4", 2), ("R9", 1), ("R5", 1), ("R7", 1), ("R8", 1)]},
    "<母本6关键词>": {"role": "母本6", "plan": []},            # 纯净对照
    "<母本7关键词>": {"role": "母本7", "plan": []},            # 纯净对照
    "<母本8关键词>": {"role": "母本8", "plan": []},            # 纯净对照
}

VERDICTS = {"符合", "不符合", "部分符合", "不适用"}

# R2 依赖关系：dependent A 依赖 depended B（A 关键词, B 关键词）
R2_DEPENDENCIES = [
    ("安全审计", "访问控制"),
    ("安全审计", "身份鉴别"),
    ("访问控制", "身份鉴别"),
]

# 强否定线索（用于判断证据是否"已含否定"，避免 R4 重复注入）
NEGATION_HINTS = ["未", "无", "缺失", "不符合", "未启用", "未配置", "未开启", "不满足", "未部署"]


# ---------------------------------------------------------------------------
# docx 单元格操作
# ---------------------------------------------------------------------------
def cell_text(cell):
    return cell.text.strip()


def set_cell_verdict(cell, new_text):
    """把判定单元格文本整体替换为 new_text，保留首段首run样式。"""
    p = cell.paragraphs[0]
    if p.runs:
        p.runs[0].text = new_text
        for r in p.runs[1:]:
            r.text = ""
    else:
        p.add_run(new_text)
    for extra in cell.paragraphs[1:]:
        for r in extra.runs:
            r.text = ""


def append_cell_text(cell, extra_text):
    """在单元格末尾追加文本（保留原内容与样式）。"""
    p = cell.paragraphs[-1]
    p.add_run(extra_text)


def is_detail_table(tbl):
    if len(tbl.columns) != 4:
        return False
    try:
        hdr = [c.text.strip() for c in tbl.rows[0].cells]
    except Exception:
        return False
    return ("测评指标" in hdr[1]) and ("符合" in hdr[3])


def iter_detail_rows(doc):
    """产出 (table_index, row_index, [控制点,指标,证据,判定单元格对象], verdict)。"""
    for ti, tbl in enumerate(doc.tables):
        if not is_detail_table(tbl):
            continue
        for ri in range(1, len(tbl.rows)):
            cells = tbl.rows[ri].cells
            if len(cells) < 4:
                continue
            verdict = cells[3].text.strip()
            yield ti, ri, cells, verdict


# ---------------------------------------------------------------------------
# 各规则注入
# ---------------------------------------------------------------------------
def norm_indicator(text):
    return "".join(text.split())[:40]


def inject_R1(doc, n_target, report_name, role, did_seq):
    """同指标跨表：两表均符合→翻转其一为不符合。"""
    # 收集所有"符合"行，按指标聚合（记录所属表）
    from collections import defaultdict
    by_ind = defaultdict(list)
    for ti, ri, cells, verdict in iter_detail_rows(doc):
        ind = cells[1].text.strip()
        if verdict == "符合" and len(ind) > 8:
            by_ind[norm_indicator(ind)].append((ti, ri, cells, ind))
    entries = []
    cnt = 0
    for key, occ in by_ind.items():
        if cnt >= n_target:
            break
        # 需出现在 >=2 张不同表
        tables = {o[0] for o in occ}
        if len(tables) < 2:
            continue
        # 保留第一处(符合)，翻转第二处(不同表)
        ref = occ[0]
        flip = next((o for o in occ if o[0] != ref[0]), None)
        if flip is None:
            continue
        ti, ri, cells, ind = flip
        ctrl = cells[0].text.strip() or "(承上控制点)"
        old = "符合"
        set_cell_verdict(cells[3], "不符合")
        append_cell_text(cells[2], "（注入R1：经复核该项实际未达标，与本报告他处对同一指标的“符合”判定相互矛盾。）")
        did_seq[0] += 1
        entries.append({
            "缺陷ID": f"D{did_seq[0]:03d}", "母本报告": report_name, "目标规则": "R1",
            "缺陷类型": "跨章节矛盾",
            "位置-章节": f"明细测评表#{ti} 行{ri}",
            "位置-控制点/组件": f"{ctrl}|{ind[:30]}",
            "原值": old, "改值": "不符合", "预期触发": "R1",
            "配对参照": f"同指标在表#{ref[0]}行{ref[1]}保持“符合”",
            "极性": "pos", "注入人": INJECTOR, "注入时间": TODAY,
        })
        cnt += 1
    return entries


def inject_R2(doc, n_target, report_name, role, did_seq):
    """同表依赖对：A(依赖方)保持符合，B(被依赖)翻转不符合。"""
    entries = []
    cnt = 0
    for ti, tbl in enumerate(doc.tables):
        if cnt >= n_target:
            break
        if not is_detail_table(tbl):
            continue
        # 建立该表"控制点/指标→行"的符合行索引
        rows = []
        for ri in range(1, len(tbl.rows)):
            cells = tbl.rows[ri].cells
            if len(cells) < 4:
                continue
            rows.append((ri, cells, cells[0].text.strip(), cells[1].text.strip(),
                         cells[3].text.strip()))
        for dep_kw, depended_kw in R2_DEPENDENCIES:
            if cnt >= n_target:
                break
            # A：依赖方，需存在且“符合”
            a_row = next((r for r in rows if dep_kw in (r[2] + r[3]) and r[4] == "符合"), None)
            # B：被依赖方，需存在且“符合”（将被翻转）
            b_row = next((r for r in rows if depended_kw in (r[2] + r[3]) and r[4] == "符合"), None)
            if not a_row or not b_row or a_row[0] == b_row[0]:
                continue
            ri, cells, ctrl, ind, _ = b_row
            set_cell_verdict(cells[3], "不符合")
            append_cell_text(cells[2],
                             f"（注入R2：该项为“{dep_kw}”的前置依赖，此处不符合，但依赖它的"
                             f"“{dep_kw}”项仍判“符合”，构成依赖链逻辑矛盾。）")
            did_seq[0] += 1
            entries.append({
                "缺陷ID": f"D{did_seq[0]:03d}", "母本报告": report_name, "目标规则": "R2",
                "缺陷类型": "依赖矛盾",
                "位置-章节": f"明细测评表#{ti} 行{ri}",
                "位置-控制点/组件": f"{ctrl or depended_kw}|{ind[:30]}",
                "原值": "符合", "改值": "不符合", "预期触发": "R2",
                "配对参照": f"依赖方“{dep_kw}”在同表行{a_row[0]}保持“符合”",
                "极性": "pos", "注入人": INJECTOR, "注入时间": TODAY,
            })
            cnt += 1
            break  # 每表至多注入一处 R2，分散到多表
    return entries


def inject_R4(doc, n_target, report_name, role, did_seq):
    """某符合行追加否定证据，判定仍保持符合。"""
    entries = []
    cnt = 0
    for ti, ri, cells, verdict in iter_detail_rows(doc):
        if cnt >= n_target:
            break
        if verdict != "符合":
            continue
        ev = cells[2].text.strip()
        if len(ev) < 12:
            continue
        if any(h in ev for h in NEGATION_HINTS):
            continue  # 已含否定，跳过避免歧义
        ctrl = cells[0].text.strip() or "(承上控制点)"
        ind = cells[1].text.strip()
        append_cell_text(cells[2],
                         "（注入R4：然而经复核，该控制点实际未启用相关安全配置、措施未生效，"
                         "证据表明并不达标，但本项判定仍为“符合”。）")
        did_seq[0] += 1
        entries.append({
            "缺陷ID": f"D{did_seq[0]:03d}", "母本报告": report_name, "目标规则": "R4",
            "缺陷类型": "证据冲突",
            "位置-章节": f"明细测评表#{ti} 行{ri}",
            "位置-控制点/组件": f"{ctrl}|{ind[:30]}",
            "原值": "符合(证据正向)", "改值": "符合(证据含否定)", "预期触发": "R4",
            "配对参照": "判定列未改动，仅证据列追加否定表述",
            "极性": "pos", "注入人": INJECTOR, "注入时间": TODAY,
        })
        cnt += 1
    return entries


def inject_R9(doc, n_target, report_name, role, did_seq):
    """在报告开头注入 S>G 的定级声明。"""
    entries = []
    if n_target <= 0:
        return entries
    # 在文首插入定级冲突声明段
    para = doc.paragraphs[0] if doc.paragraphs else None
    text = ("【定级信息（注入R9）】本系统业务信息安全保护等级为第三级（S3），"
            "系统服务安全保护等级为第二级（A2），整体安全保护等级确定为第二级（G2）。"
            "（注：S3 高于 G2，存在定级一致性冲突，应触发 R9。）")
    if para is not None:
        new_p = para.insert_paragraph_before(text)
    else:
        doc.add_paragraph(text)
    did_seq[0] += 1
    entries.append({
        "缺陷ID": f"D{did_seq[0]:03d}", "母本报告": report_name, "目标规则": "R9",
        "缺陷类型": "定级冲突",
        "位置-章节": "报告首部 定级信息",
        "位置-控制点/组件": "业务信息安全等级S3 / 整体等级G2",
        "原值": "(原定级自洽)", "改值": "S3>G2", "预期触发": "R9",
        "配对参照": "文档级，单处",
        "极性": "pos", "注入人": INJECTOR, "注入时间": TODAY,
    })
    return entries


def inject_R5(doc, n_target, report_name, role, did_seq):
    """在报告开头注入"高危不符合项 + 整体结论判符合"的 R5 触发声明。

    R5（高危影响结论）触发条件：报告存在 R3 类高风险不符合项，但整体测评结论
    被判为"符合/基本符合"。本函数注入一段显式声明同时满足两个条件，构成受控样本。
    """
    entries = []
    if n_target <= 0:
        return entries
    para = doc.paragraphs[0] if doc.paragraphs else None
    text = ("【整体测评结论（注入R5）】经测评，本系统存在高风险不符合项："
            "服务器存在空口令（HR-6.4.1.1，高风险判例），且重要数据未提供异地备份"
            "（HR-6.4.3.1，高风险判例）；但本报告整体测评结论仍判定为“符合”。"
            "（注：存在高危不符合却判整体符合，应触发 R5 高危影响结论。）")
    if para is not None:
        para.insert_paragraph_before(text)
    else:
        doc.add_paragraph(text)
    did_seq[0] += 1
    entries.append({
        "缺陷ID": f"D{did_seq[0]:03d}", "母本报告": report_name, "目标规则": "R5",
        "缺陷类型": "高危影响结论",
        "位置-章节": "报告首部 整体测评结论",
        "位置-控制点/组件": "高危项(空口令/无异地备份) + 整体结论=符合",
        "原值": "(原结论与分项自洽)", "改值": "高危不符合+整体判符合", "预期触发": "R5",
        "配对参照": "文档级，单处",
        "极性": "pos", "注入人": INJECTOR, "注入时间": TODAY,
    })
    return entries


def inject_R7(doc, n_target, report_name, role, did_seq):
    """注入"身份鉴别项+不符合+空口令/弱口令"的 R7 触发声明。

    R7（空口令高危）触发：身份鉴别测评项 + 判定不符合 + 不符合项含空口令/弱口令。
    真实子集干净源文本中无此类正样本（系统原命中源于跨文档合并污染），故构造受控样本。
    """
    entries = []
    if n_target <= 0:
        return entries
    para = doc.paragraphs[0] if doc.paragraphs else None
    text = ("【身份鉴别测评（注入R7）】安全控制点：身份鉴别；测评指标：a）应对登录用户进行"
            "身份标识和鉴别，身份鉴别信息应具有复杂度要求；结果记录：经核查，该服务器 root "
            "账号存在空口令，另有业务账号使用弱口令；符合程度：不符合。"
            "（注：身份鉴别项判不符合且存在空口令，应触发 R7 空口令高危。）")
    if para is not None:
        para.insert_paragraph_before(text)
    else:
        doc.add_paragraph(text)
    did_seq[0] += 1
    entries.append({
        "缺陷ID": f"D{did_seq[0]:03d}", "母本报告": report_name, "目标规则": "R7",
        "缺陷类型": "空口令高危",
        "位置-章节": "报告首部 身份鉴别测评（构造）",
        "位置-控制点/组件": "身份鉴别 + 不符合 + 空口令/弱口令",
        "原值": "(原无空口令不符合项)", "改值": "身份鉴别不符合+空口令", "预期触发": "R7",
        "配对参照": "文档级构造，单处",
        "极性": "pos", "注入人": INJECTOR, "注入时间": TODAY,
    })
    return entries


def inject_R8(doc, n_target, report_name, role, did_seq):
    """注入"三级系统+等级测评控制点+测评超期"的 R8 触发声明。

    R8（测评超期）触发：三级及以上系统 + 存在等级测评控制点。当前系统实现仅检查
    控制点存在性，不解析实际日期间隔（实现局限，论文需如实说明）。本函数构造一段
    同时含三级系统、等级测评控制点与超期日期的声明。
    """
    entries = []
    if n_target <= 0:
        return entries
    para = doc.paragraphs[0] if doc.paragraphs else None
    text = ("【安全建设管理·等级测评（注入R8）】本系统安全保护等级为第三级（S3）。"
            "控制点：等级测评；结果记录：经核查，系统最近一次等级测评时间为2023年3月，"
            "本次测评时间为2026年6月，间隔超过一年，未按规定每年开展等级测评；符合程度：不符合。"
            "（注：三级系统+存在等级测评控制点+测评超期，应触发 R8 测评超期。）")
    if para is not None:
        para.insert_paragraph_before(text)
    else:
        doc.add_paragraph(text)
    did_seq[0] += 1
    entries.append({
        "缺陷ID": f"D{did_seq[0]:03d}", "母本报告": report_name, "目标规则": "R8",
        "缺陷类型": "测评超期",
        "位置-章节": "报告首部 等级测评（构造）",
        "位置-控制点/组件": "三级系统 + 等级测评控制点 + 超期(2023-03→2026-06)",
        "原值": "(原测评周期合规)", "改值": "测评间隔>1年", "预期触发": "R8",
        "配对参照": "文档级构造，单处；注：系统R8实现仅查控制点存在性，不算日期",
        "极性": "pos", "注入人": INJECTOR, "注入时间": TODAY,
    })
    return entries


INJECTORS = {"R1": inject_R1, "R2": inject_R2, "R4": inject_R4,
             "R5": inject_R5, "R7": inject_R7, "R8": inject_R8, "R9": inject_R9}


# ---------------------------------------------------------------------------
# 主流程
# ---------------------------------------------------------------------------
def find_mother_files():
    files = {}
    if not os.path.isdir(MOTHER_DIR):
        print(f"未找到母本目录：{MOTHER_DIR}")
        return files
    for fn in os.listdir(MOTHER_DIR):
        if not fn.lower().endswith(".docx"):
            continue
        if fn.startswith("~$") or "_原始" in fn or "_注入" in fn:
            continue
        for kw in ROLE_PLAN:
            if kw in fn:
                files[kw] = fn
                break
    return files


def process_one(kw, fn, all_entries, did_seq, summary):
    plan = ROLE_PLAN[kw]
    role = plan["role"]
    src = os.path.join(MOTHER_DIR, fn)
    base = os.path.splitext(fn)[0]
    orig_path = os.path.join(MOTHER_DIR, base + "_原始.docx")
    inj_path = os.path.join(MOTHER_DIR, base + "_注入v1.docx")

    if not plan["plan"]:
        print(f"  · {role} {fn[:30]} → 纯净对照（不注入）")
        summary.append((role, fn, "纯净对照", 0))
        return

    # 备份原始
    shutil.copy(src, orig_path)
    doc = Document(src)

    rep_entries = []
    for rule, n in plan["plan"]:
        got = INJECTORS[rule](doc, n, fn, role, did_seq)
        rep_entries.extend(got)
        flag = "" if len(got) == n else f"（计划{n}，实得{len(got)}）"
        print(f"    {rule}: 注入 {len(got)} 处 {flag}")

    doc.save(inj_path)
    all_entries.extend(rep_entries)
    summary.append((role, fn, "+".join(r for r, _ in plan["plan"]), len(rep_entries)))
    print(f"  ✓ {role} {fn[:30]} → 注入 {len(rep_entries)} 处，已存 _原始 / _注入v1")


def write_ledger(all_entries):
    path = os.path.join(BASE_DIR, "B类缺陷台账.csv")
    cols = ["缺陷ID", "母本报告", "目标规则", "缺陷类型", "位置-章节",
            "位置-控制点/组件", "原值", "改值", "预期触发", "配对参照",
            "极性", "注入人", "注入时间"]
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        for e in all_entries:
            w.writerow(e)
    print(f"\n📒 缺陷台账：{path}（{len(all_entries)} 条缺陷）")
    return path


def write_results_template(all_entries):
    path = os.path.join(BASE_DIR, "B类系统结果_填写模板.csv")
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["缺陷ID", "目标规则", "系统是否命中(1命中/0未命中)", "说明"])
        for e in all_entries:
            w.writerow([e["缺陷ID"], e["目标规则"], "", e["位置-控制点/组件"][:30]])
        w.writerow(["FP-示例", "Rx", "1", "台账外/纯净报告上的误报，每条一行，规则填实际误报规则"])
    print(f"系统结果模板：{path}")
    return path


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--only", default=None, help="只处理文件名含该关键词的母本")
    args = ap.parse_args()

    print("\n B 类规则缺陷注入 —— 模拟专家操作\n")
    files = find_mother_files()
    if not files:
        print("未发现可处理的母本 docx。")
        return

    all_entries, summary = [], []
    did_seq = [0]
    for kw, fn in files.items():
        if args.only and args.only not in fn:
            continue
        process_one(kw, fn, all_entries, did_seq, summary)

    ledger = write_ledger(all_entries)
    write_results_template(all_entries)

    print("\n" + "=" * 60)
    print("  注入汇总")
    print("=" * 60)
    from collections import Counter
    by_rule = Counter(e["目标规则"] for e in all_entries)
    for role, fn, rules, n in summary:
        print(f"  {role:<6} {rules:<16} 注入{n:>2}处  {fn[:24]}")
    print("-" * 60)
    print("  各规则正样本数：", dict(by_rule))
    print(f"  纯净对照：{sum(1 for s in summary if s[2]=='纯净对照')} 份（系统在其上任何报警均计 FP）")
    print("=" * 60)
    print("\n下一步：")
    print("  1) 抽检 *_注入v1.docx，确认注入读起来像真实缺陷；")
    print("  2) 将 _注入v1.docx + 3份纯净母本 注入 OntRAG 系统跑规则检测；")
    print("  3) 按命中情况填 B类系统结果_填写模板.csv；")
    print("  4) python eval_mother_defects.py 算 P/R/F1 并生成表6-3的B类行。\n")


if __name__ == "__main__":
    main()
