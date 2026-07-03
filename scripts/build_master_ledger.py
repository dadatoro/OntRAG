#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
OntRAG 统一实验总账生成器（GitHub 公开版）
把分散的实验产出（E1 + 8 条规则）聚合为一张脱敏总账，供审稿专家核对数据。

数据合规：真实报告名→匿名 母本M1…M8；仅输出聚合指标与 GB/T 标准控制点名；
不含被测单位标识、不符合项原文。原始报告与含真实名的台账不公开。

输出：master_experiment_ledger.md / .csv / B类缺陷台账_公开版.csv
用法：python build_master_ledger.py
"""
import os, csv, re
from datetime import date

BASE = os.path.dirname(os.path.abspath(__file__))
B_DIR = os.path.join(BASE, "B类规则R1、R2、R4、R9")

# 注：真实母本文件名→匿名编号 的映射键在公开版中以占位符替代（本地私有版含真实映射）。
# 公开仓库不含真实报告，故此映射对复现者不适用；保留结构以说明脱敏逻辑。
ANON = {"<母本1文件名关键词>":"母本M1","<母本2文件名关键词>":"母本M2",
        "<母本3文件名关键词>":"母本M3","<母本4文件名关键词>":"母本M4",
        "<母本5文件名关键词>":"母本M5","<母本6文件名关键词>":"母本M6",
        "<母本7文件名关键词>":"母本M7","<母本8文件名关键词>":"母本M8"}

def anonymize(name):
    for kw, a in ANON.items():
        if kw in name:
            return a
    return "母本M?"

def read_dict(path):
    if not os.path.exists(path):
        return None
    try:
        return list(csv.DictReader(open(path, encoding="utf-8-sig")))
    except Exception:
        return None

def read_csv(path):
    if not os.path.exists(path):
        return None
    try:
        return list(csv.reader(open(path, encoding="utf-8-sig")))
    except Exception:
        return None

def bclass_counts():
    rows = read_dict(os.path.join(B_DIR, "B类缺陷台账.csv"))
    counts = {}
    if rows:
        for r in rows:
            rule = (r.get("目标规则") or "").strip()
            if rule:
                counts[rule] = counts.get(rule, 0) + 1
    return counts

def bclass_filled():
    rows = read_csv(os.path.join(B_DIR, "B类系统结果_填写模板.csv"))
    if not rows:
        return False
    for row in rows[1:]:
        if len(row) >= 3 and re.match(r"^D\d+$", row[0].strip()) and row[2].strip() in ("0","1"):
            return True
    return False

def build_registry():
    bc = bclass_counts()
    bstat = "已实测" if bclass_filled() else "待实测(已注入,待系统跑)"
    R = []
    def add(**kw): R.append(kw)
    add(ID="E1-ETA", 类别="E1实体抽取", 项目="实体类型准确率(完整)", 论文表="表6-2",
        样本="35份真实", 样本类型="真实", P="—", R="—", F1="—",
        值="ETA=99.93%/TDR=0.07%", 状态="定稿", 脚本="entity_stats.py")
    add(ID="E1-消融", 类别="E1实体抽取", 项目="四配置消融B2/B3/B5-/B5", 论文表="表6-2",
        样本="5份子集", 样本类型="真实", P="—", R="—", F1="—",
        值="ETA 0/98.52/100/99.93%", 状态="定稿", 脚本="entity_stats.py")
    add(ID="R3-原词", 类别="规则检测", 项目="R3高危(原关键词快筛)", 论文表="表6-3",
        样本="19真高危", 样本类型="真实", P="0.31", R="0.21", F1="0.25",
        值="快筛~100ms", 状态="定稿", 脚本="r3_online_retest.py")
    add(ID="R3-扩词", 类别="规则检测", 项目="R3高危(扩展关键词快筛)", 论文表="表6-3",
        样本="19真高危", 样本类型="真实", P="0.50", R="0.84", F1="0.63",
        值="线上实测(2026-07-02): TP16/FP16/FN3", 状态="定稿", 脚本="r3_online_retest.py")
    add(ID="R3-复核", 类别="规则检测", 项目="R3高危(扩词+LLM复核)", 论文表="表6-3",
        样本="19真高危", 样本类型="真实", P="1.00", R="0.84", F1="0.91",
        值="线上实测: 复核剔尽16FP、保留16TP，s=v=1.00", 状态="定稿", 脚本="r3_online_retest.py")
    # B类实测(2026-06-30)：R1可检出但粒度粗(FP高)，R2/R4/R9依赖的图结构抽取层未产出，
    # 故不填P/R/F1，如实标注评测状态（详见论文6.5.1）
    meta = {
        "R1":("同组件跨章节矛盾","构造","结构限制:同指标跨章节被抽为异名实体,同组件锚定失效(待跨章节实体归并)"),
        "R2":("依赖链逻辑矛盾","构造","待抽取层产出依赖边(实测0触发)"),
        "R4":("证据与结论不一致","构造","待抽取层产出证据否定标注(实测0触发)"),
        "R5":("高危影响结论","构造","评测协议就绪(30处版未含)"),
        "R7":("空口令高危","构造","评测协议就绪(30处版未含)"),
        "R8":("测评超期","构造","仅存在性检查,日期计算待补"),
        "R9":("定级一致性","构造","待抽取层产出结构化定级(实测0触发)"),
    }
    for rule in ["R1","R2","R4","R5","R7","R8","R9"]:
        name, st, status = meta[rule]
        n = bc.get(rule, 0)
        add(ID=rule, 类别="规则检测", 项目=rule+" "+name, 论文表="表6-4",
            样本=str(n)+"处注入", 样本类型=st, P="—", R="—", F1="—",
            值=status, 状态="后续工作/能力边界",
            脚本="simulate_expert_injection.py→eval_mother_defects.py")
    add(ID="效率隔离", 类别="查询/隔离", 项目="查询效率+文档隔离", 论文表="表6-5",
        样本="对照", 样本类型="真实", P="—", R="—", F1="—",
        值="隔离100%/污染0%", 状态="定稿", 脚本="—")
    add(ID="组件消融", 类别="消融", 项目="核心组件消融", 论文表="表6-6",
        样本="—", 样本类型="真实", P="—", R="—", F1="—",
        值="ETA/P(R3)/QL", 状态="定稿", 脚本="—")
    add(ID="动态本体", 类别="架构", 项目="动态本体适应性", 论文表="表6-7",
        样本="—", 样本类型="真实", P="—", R="—", F1="—",
        值="89%免重索引", 状态="定稿", 脚本="—")
    return R

COLS = ["ID","类别","项目","论文表","样本","样本类型","P","R","F1","值","状态","脚本"]

def write_csv(reg):
    out = os.path.join(BASE, "master_experiment_ledger.csv")
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=COLS)
        w.writeheader()
        for r in reg:
            w.writerow({k: r.get(k, "") for k in COLS})
    return out

def write_md(reg):
    out = os.path.join(BASE, "master_experiment_ledger.md")
    n_done = sum(1 for r in reg if r["状态"] == "定稿")
    n_wait = sum(1 for r in reg if "待" in r["状态"])
    L = []
    L.append("# OntRAG 实验总账（审稿数据核对用）")
    L.append("")
    L.append("> 生成日期：" + date.today().isoformat() + " | 共 " + str(len(reg))
             + " 个数据点：定稿 " + str(n_done) + "，待实测 " + str(n_wait))
    L.append("")
    L.append("> **数据合规**：脱敏聚合数据。真实报告名已匿名为 母本M1…M8；"
             "仅含样本量与 P/R/F1 等聚合指标和 GB/T 标准控制点名；不含被测单位标识与原文。")
    L.append("")
    L.append("## 实验状态总览")
    L.append("")
    L.append("| ID | 类别 | 项目 | 论文表 | 样本类型 | 样本量 | P | R | F1 | 状态 |")
    L.append("|----|----|----|----|----|----|----|----|----|----|")
    for r in reg:
        cells = [r["ID"], r["类别"], r["项目"], r["论文表"], r["样本类型"],
                 r["样本"], r["P"], r["R"], r["F1"], r["状态"]]
        L.append("| " + " | ".join(cells) + " |")
    L.append("")
    L.append("## 数据来源与可复现性")
    L.append("")
    L.append("| ID | 当前值/说明 | 复现脚本 |")
    L.append("|----|----|----|")
    for r in reg:
        L.append("| " + r["ID"] + " | " + r["值"] + " | `" + r["脚本"] + "` |")
    L.append("")
    L.append("## 方法学说明")
    L.append("")
    L.append("- **真实样本**：直接来自 35 份真实等保测评报告（E1、R3）。")
    L.append("- **构造样本**：R1/R2/R4/R5/R7/R8/R9 在真实报告中缺乏自然缺陷，"
             "采用变异测试（mutation testing）在 8 份独立母本上注入已知缺陷构成受控评测集，"
             "注入台账见 `B类缺陷台账_公开版.csv`（母本名已匿名）。")
    L.append("- **R8 实现局限**：当前 R8 仅检测三级系统是否存在等级测评控制点作为超期提示，"
             "尚未解析实际测评日期间隔，精确日期计算留作后续工作。")
    L.append("- **R7 说明**：干净源文本无自然空口令正样本（详见 `r7_r8_check.py`），采用构造样本评测。")
    open(out, "w", encoding="utf-8").write("\n".join(L) + "\n")
    return out

def write_public_bledger():
    rows = read_dict(os.path.join(B_DIR, "B类缺陷台账.csv"))
    if not rows:
        return None
    out = os.path.join(BASE, "B类缺陷台账_公开版.csv")
    head = ["缺陷ID","母本报告(匿名)","目标规则","缺陷类型","位置-控制点(GB/T标准项)",
            "原值","改值","预期触发","极性"]
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(head)
        for r in rows:
            ctrl = (r.get("位置-控制点/组件", "").split("|")[0]).strip()
            w.writerow([r.get("缺陷ID",""), anonymize(r.get("母本报告","")),
                        r.get("目标规则",""), r.get("缺陷类型",""), ctrl,
                        r.get("原值",""), r.get("改值",""), r.get("预期触发",""), r.get("极性","")])
    return out

def main():
    print("\n生成 OntRAG 统一实验总账（GitHub 公开版）\n")
    reg = build_registry()
    c = write_csv(reg)
    m = write_md(reg)
    p = write_public_bledger()
    print("产出（均脱敏、可公开）：")
    print("  · " + os.path.basename(m) + "   （审稿人看这个）")
    print("  · " + os.path.basename(c) + "  （机读）")
    if p:
        print("  · " + os.path.basename(p) + "      （脱敏缺陷台账）")
    print("\n" + "=" * 72)
    for r in reg:
        prf = (r["P"] + "/" + r["R"] + "/" + r["F1"]) if r["P"] != "—" else "—"
        print("  " + r["ID"].ljust(9) + r["论文表"].ljust(7) + r["样本类型"].ljust(20)
              + prf.ljust(16) + r["状态"])
    print("=" * 72)
    n_wait = sum(1 for r in reg if "待" in r["状态"])
    print("\n  待实测 " + str(n_wait) + " 项。R3 表6-3已按线上实测定稿口径写入。\n")

if __name__ == "__main__":
    main()
