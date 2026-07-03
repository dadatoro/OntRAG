#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
B 类规则评测器（R1 / R2 / R4 / R9）
=====================================
把"系统检测输出"与缺陷真值台账 b_defects_manifest.csv 自动比对，
计算每条规则及总体的 P / R / F1，直接产出论文表 6-3 的 B 类汇总行。

检测单元（defect unit）说明：
  • R1/R2 的"正样本"由一对跨章节/依赖的行构成 → 合为 1 个缺陷单元；
  • R4 的两个正样本相互独立 → 2 个缺陷单元；
  • R9 的正样本为 1 个缺陷单元；
  • 干扰负样本各为 1 个单元，期望系统【不命中】。

评测口径：
  TP = 正样本单元被正确检出
  FN = 正样本单元被漏检
  FP = 干扰负样本单元被误命中（误报）
  TN = 干扰负样本单元未被命中（正确）
  P = TP/(TP+FP)   R = TP/(TP+FN)   F1 = 2PR/(P+R)

输入：系统检测结果 b_system_results.csv（两列：规则, 命中用例ID）
      —— 若文件不存在，本脚本会生成填写模板，并用"完美检测"做一次自检演示。

用法：
    python demo/eval_b_defects.py            # 无结果文件→生成模板+自检演示
    python demo/eval_b_defects.py --results b_system_results.csv
"""

import os
import csv
import sys
import argparse

DEMO_DIR = os.path.dirname(os.path.abspath(__file__))
MANIFEST = os.path.join(DEMO_DIR, "b_defects_manifest.csv")
RESULTS_DEFAULT = os.path.join(DEMO_DIR, "b_system_results.csv")

RULE_TITLES = {
    "R1": "R1 同组件跨章节矛盾",
    "R2": "R2 依赖链逻辑矛盾",
    "R4": "R4 证据与结论不一致",
    "R9": "R9 定级一致性约束",
}

# ---------------------------------------------------------------------------
# 缺陷单元定义：把台账中的行分组为"检测单元"
#   unit_id -> dict(rule, polarity, case_ids=[...])
# 正样本单元期望被检出；负样本单元期望不被命中。
# ---------------------------------------------------------------------------
DEFECT_UNITS = {
    # R1：成对行合为 1 个正样本单元
    "R1-D1": {"rule": "R1", "polarity": "pos", "case_ids": ["R1-pos-1", "R1-pos-1b"]},
    "R1-N1": {"rule": "R1", "polarity": "neg", "case_ids": ["R1-neg-1"]},
    # R2：成对行合为 1 个正样本单元
    "R2-D1": {"rule": "R2", "polarity": "pos", "case_ids": ["R2-pos-1", "R2-pos-1b"]},
    "R2-N1": {"rule": "R2", "polarity": "neg", "case_ids": ["R2-neg-1"]},
    # R4：两个独立正样本单元
    "R4-D1": {"rule": "R4", "polarity": "pos", "case_ids": ["R4-pos-1"]},
    "R4-D2": {"rule": "R4", "polarity": "pos", "case_ids": ["R4-pos-2"]},
    "R4-N1": {"rule": "R4", "polarity": "neg", "case_ids": ["R4-neg-1"]},
    # R9：1 个正样本单元
    "R9-D1": {"rule": "R9", "polarity": "pos", "case_ids": ["R9-pos-1"]},
    "R9-N1": {"rule": "R9", "polarity": "neg", "case_ids": ["R9-neg-1"]},
}


# ---------------------------------------------------------------------------
# 校验：缺陷单元与台账一致
# ---------------------------------------------------------------------------
def load_manifest_case_ids():
    if not os.path.exists(MANIFEST):
        print(f"⚠️  未找到台账 {MANIFEST}，请先运行 inject_b_defects.py")
        return None
    ids = set()
    with open(MANIFEST, encoding="utf-8-sig") as f:
        for i, row in enumerate(csv.reader(f)):
            if i == 0 or not row:
                continue
            ids.add(row[0])
    return ids


def verify_units_against_manifest():
    manifest_ids = load_manifest_case_ids()
    if manifest_ids is None:
        return False
    unit_ids = set()
    for u in DEFECT_UNITS.values():
        unit_ids.update(u["case_ids"])
    missing = manifest_ids - unit_ids
    extra = unit_ids - manifest_ids
    if missing:
        print(f"⚠️  台账中有用例未纳入检测单元：{sorted(missing)}")
    if extra:
        print(f"⚠️  检测单元引用了台账不存在的用例：{sorted(extra)}")
    return not (missing or extra)


# ---------------------------------------------------------------------------
# 读取系统检测结果
# ---------------------------------------------------------------------------
def load_system_results(path):
    """返回 set of (rule, case_id) —— 系统判定命中的（规则,用例）对。"""
    hits = set()
    with open(path, encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        for i, row in enumerate(reader):
            if not row or row[0].strip().startswith("#"):
                continue
            if i == 0 and ("规则" in row[0] or "rule" in row[0].lower()):
                continue  # 表头
            if len(row) < 2:
                continue
            rule = row[0].strip()
            case_id = row[1].strip()
            if rule and case_id:
                hits.add((rule, case_id))
    return hits


def write_results_template(path):
    """生成填写模板：列出所有用例，命中列留空待填。"""
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["规则", "命中用例ID", "# 系统是否命中该用例：命中则保留此行，未命中请删除该行或留空"])
        for uid, u in DEFECT_UNITS.items():
            for cid in u["case_ids"]:
                mark = "pos期望命中" if u["polarity"] == "pos" else "neg期望不命中"
                w.writerow([u["rule"], cid, f"# {mark}（请按系统实际输出保留/删除本行）"])
    print(f"📝 已生成填写模板：{path}")
    print("   用法：把系统【实际命中】的(规则,用例ID)行保留，未命中的行删除，再重跑本脚本。")


def simulate_perfect_results():
    """完美检测：所有正样本命中、所有负样本不命中。用于自检演示。"""
    hits = set()
    for u in DEFECT_UNITS.values():
        if u["polarity"] == "pos":
            # 命中正样本单元中的代表性用例（取第一个即可触发单元）
            hits.add((u["rule"], u["case_ids"][0]))
    return hits


# ---------------------------------------------------------------------------
# 评测核心
# ---------------------------------------------------------------------------
def unit_is_hit(unit, system_hits):
    """单元被命中 = 系统对该单元任一用例以正确规则命中。"""
    rule = unit["rule"]
    return any((rule, cid) in system_hits for cid in unit["case_ids"])


def evaluate(system_hits):
    # 按规则聚合 TP/FN/FP/TN
    per_rule = {}
    for rule in ("R1", "R2", "R4", "R9"):
        per_rule[rule] = {"TP": 0, "FN": 0, "FP": 0, "TN": 0, "units": []}

    for uid, unit in DEFECT_UNITS.items():
        rule = unit["rule"]
        hit = unit_is_hit(unit, system_hits)
        if unit["polarity"] == "pos":
            key = "TP" if hit else "FN"
        else:
            key = "FP" if hit else "TN"
        per_rule[rule][key] += 1
        per_rule[rule]["units"].append((uid, unit["polarity"], hit, key))

    return per_rule


def prf(tp, fp, fn):
    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * p * r / (p + r) if (p + r) else 0.0
    return p, r, f1


def report(per_rule, source_label):
    print("\n" + "=" * 72)
    print(f"  B 类规则评测结果  （检测结果来源：{source_label}）")
    print("=" * 72)

    # 明细
    for rule in ("R1", "R2", "R4", "R9"):
        d = per_rule[rule]
        print(f"\n▶ {RULE_TITLES[rule]}")
        for uid, pol, hit, key in d["units"]:
            mark = "命中" if hit else "未命中"
            flag = {"TP": "✓ TP", "FN": "✗ FN(漏检)", "FP": "✗ FP(误报)", "TN": "✓ TN"}[key]
            print(f"    {uid:<8} [{pol}] 系统{mark:<6} → {flag}")
        p, r, f1 = prf(d["TP"], d["FP"], d["FN"])
        print(f"    小计：TP={d['TP']} FN={d['FN']} FP={d['FP']} TN={d['TN']}"
              f"  →  P={p:.2f} R={r:.2f} F1={f1:.2f}")

    # 汇总（B 类合并）
    TP = sum(per_rule[r]["TP"] for r in per_rule)
    FN = sum(per_rule[r]["FN"] for r in per_rule)
    FP = sum(per_rule[r]["FP"] for r in per_rule)
    TN = sum(per_rule[r]["TN"] for r in per_rule)
    P, R, F1 = prf(TP, FP, FN)

    print("\n" + "-" * 72)
    print(f"  B 类合计：TP={TP} FN={FN} FP={FP} TN={TN}")
    print(f"  B 类总体： P={P:.2f}   R={R:.2f}   F1={F1:.2f}")
    print("=" * 72)

    # 论文表 6-3 可粘行
    print("\n  ★ 论文表 6-3「全部 8 规则」B 类汇总行（Markdown，可直接粘贴）：\n")
    print("  | 规则类别 | P↑ | R↑ | F1↑ | 备注 |")
    print("  |----------|------|------|-------|------|")
    for rule in ("R1", "R2", "R4", "R9"):
        d = per_rule[rule]
        p, r, f1 = prf(d["TP"], d["FP"], d["FN"])
        n_pos = d["TP"] + d["FN"]
        n_neg = d["FP"] + d["TN"]
        print(f"  | {rule}（{RULE_TITLES[rule][3:]}） | {p:.2f} | {r:.2f} | {f1:.2f} "
              f"| 正样本{n_pos}/干扰{n_neg} |")
    print(f"  | **B类合计** | **{P:.2f}** | **{R:.2f}** | **{F1:.2f}** "
          f"| 正样本{TP+FN}/干扰{FP+TN} |")
    print()
    return P, R, F1


# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--results", default=None, help="系统检测结果CSV（规则,命中用例ID）")
    args = ap.parse_args()

    print("\n🧪 B 类规则评测器（R1/R2/R4/R9）\n")

    if not verify_units_against_manifest():
        print("（缺陷单元与台账存在出入，请核对后再评测）\n")
        # 继续运行，便于调试

    results_path = args.results or RESULTS_DEFAULT
    if os.path.exists(results_path):
        system_hits = load_system_results(results_path)
        print(f"已读取系统检测结果：{results_path}（{len(system_hits)} 条命中）")
        report(evaluate(system_hits), os.path.basename(results_path))
    else:
        print(f"未找到系统结果文件 {os.path.basename(results_path)}。")
        write_results_template(results_path)
        print("\n—— 以下为「完美检测」自检演示（验证脚本与口径正确）——")
        report(evaluate(simulate_perfect_results()), "完美检测模拟")
        print("提示：用系统真实输出覆盖模板后，重跑：")
        print(f"      python demo/eval_b_defects.py --results {os.path.basename(results_path)}\n")


if __name__ == "__main__":
    main()
