#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
B 类母本缺陷评测器（台账驱动，通用）
=====================================
读取「缺陷台账 B类缺陷台账.csv」+「系统结果 B类系统结果_填写模板.csv」，
自动计算每条规则及 B 类总体的 P / R / F1，并生成论文表 6-3 的 B 类汇总行。

评测口径（对应操作手册第六节）：
  TP = 台账缺陷被系统命中（结果文件中该缺陷ID标 1）
  FN = 台账缺陷未被命中（标 0 或缺失）
  FP = 系统在台账外位置/纯净报告上报警（结果文件中以 FP- 开头的行，每行一个误报）
  TN = 不直接计数（纯净报告未报警即正确，体现在 FP=0）
  P = TP/(TP+FP)   R = TP/(TP+FN)   F1 = 2PR/(P+R)

系统结果文件格式（B类系统结果_填写模板.csv）：
  列1 缺陷ID（台账中的ID，或 FP-x 表示一处误报）
  列2 目标规则（FP 行填该误报对应的规则）
  列3 系统是否命中（1/0；FP 行恒为 1）

用法：
  python eval_mother_defects.py
  python eval_mother_defects.py --ledger B类缺陷台账.csv --results B类系统结果_填写模板.csv
若无结果文件或结果全空，则按"完美检测"自检演示（验证脚本与口径）。
"""

import os
import csv
import sys
import argparse
from collections import defaultdict

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
LEDGER_DEFAULT = os.path.join(BASE_DIR, "B类缺陷台账.csv")
RESULTS_DEFAULT = os.path.join(BASE_DIR, "B类系统结果_填写模板.csv")

RULE_TITLES = {
    "R1": "R1 同组件跨章节矛盾",
    "R2": "R2 依赖链逻辑矛盾",
    "R4": "R4 证据与结论不一致",
    "R5": "R5 高危影响结论",
    "R7": "R7 空口令高危",
    "R8": "R8 测评超期",
    "R9": "R9 定级一致性约束",
}
RULES = ["R1", "R2", "R4", "R5", "R7", "R8", "R9"]


def load_ledger(path):
    """返回 {缺陷ID: 规则}。"""
    defects = {}
    with open(path, encoding="utf-8-sig") as f:
        for row in csv.DictReader(f):
            did = (row.get("缺陷ID") or "").strip()
            rule = (row.get("目标规则") or row.get("预期触发") or "").strip()
            if did and rule:
                defects[did] = rule
    return defects


def load_results(path):
    """返回 (hit_ids:set, fp_list:[规则,...])。"""
    hit_ids, fp_list = set(), []
    if not os.path.exists(path):
        return None, None
    with open(path, encoding="utf-8-sig") as f:
        reader = csv.reader(f)
        for i, row in enumerate(reader):
            if not row or not row[0].strip() or row[0].strip().startswith("#"):
                continue
            did = row[0].strip()
            if i == 0 and ("缺陷ID" in did or "ID" in did):
                continue
            rule = row[1].strip() if len(row) > 1 else ""
            hit = row[2].strip() if len(row) > 2 else ""
            if did.upper().startswith("FP"):
                if hit in ("1", "命中", "yes", "Y"):
                    fp_list.append(rule or "?")
                continue
            if hit == "1":
                hit_ids.add(did)
    return hit_ids, fp_list


def prf(tp, fp, fn):
    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * p * r / (p + r) if (p + r) else 0.0
    return p, r, f1


def evaluate(defects, hit_ids, fp_list):
    per = {r: {"TP": 0, "FN": 0, "FP": 0} for r in RULES}
    # TP/FN
    for did, rule in defects.items():
        if rule not in per:
            per.setdefault(rule, {"TP": 0, "FN": 0, "FP": 0})
        if did in hit_ids:
            per[rule]["TP"] += 1
        else:
            per[rule]["FN"] += 1
    # FP
    for rule in fp_list:
        per.setdefault(rule, {"TP": 0, "FN": 0, "FP": 0})
        per[rule]["FP"] += 1
    return per


def report(per, source_label):
    print("\n" + "=" * 72)
    print(f"  B 类母本评测结果  （结果来源：{source_label}）")
    print("=" * 72)
    TP = FN = FP = 0
    for rule in RULES:
        d = per.get(rule, {"TP": 0, "FN": 0, "FP": 0})
        p, r, f1 = prf(d["TP"], d["FP"], d["FN"])
        TP += d["TP"]; FN += d["FN"]; FP += d["FP"]
        print(f"  {RULE_TITLES.get(rule, rule):<22} "
              f"TP={d['TP']:>2} FN={d['FN']:>2} FP={d['FP']:>2}  →  "
              f"P={p:.2f} R={r:.2f} F1={f1:.2f}")
    P, R, F1 = prf(TP, FP, FN)
    print("-" * 72)
    print(f"  B 类合计：TP={TP} FN={FN} FP={FP}  →  P={P:.2f} R={R:.2f} F1={F1:.2f}")
    print("=" * 72)

    print("\n  ★ 论文表 6-3「全部 8 规则」B 类汇总行（Markdown，可直接粘贴）：\n")
    print("  | 规则 | P↑ | R↑ | F1↑ | 备注 |")
    print("  |------|------|------|-------|------|")
    for rule in RULES:
        d = per.get(rule, {"TP": 0, "FN": 0, "FP": 0})
        p, r, f1 = prf(d["TP"], d["FP"], d["FN"])
        print(f"  | {rule} | {p:.2f} | {r:.2f} | {f1:.2f} "
              f"| 正样本{d['TP']+d['FN']}、误报{d['FP']} |")
    print(f"  | **B类合计** | **{P:.2f}** | **{R:.2f}** | **{F1:.2f}** "
          f"| 正样本{TP+FN}、误报{FP} |")
    print()
    return P, R, F1


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ledger", default=LEDGER_DEFAULT)
    ap.add_argument("--results", default=RESULTS_DEFAULT)
    args = ap.parse_args()

    print("\n🧪 B 类母本缺陷评测器（台账驱动）\n")
    if not os.path.exists(args.ledger):
        print(f"未找到台账 {args.ledger}，请先运行 simulate_expert_injection.py")
        return
    defects = load_ledger(args.ledger)
    print(f"台账缺陷数：{len(defects)}（", dict((r, sum(1 for v in defects.values() if v == r)) for r in RULES), "）")

    hit_ids, fp_list = load_results(args.results)
    if hit_ids is None or (not hit_ids and not fp_list):
        print(f"\n未找到有效系统结果（{os.path.basename(args.results)}），按「完美检测」自检演示：")
        hit_ids = set(defects.keys())
        fp_list = []
        report(evaluate(defects, hit_ids, fp_list), "完美检测模拟")
        print("提示：用系统真实命中情况填写结果文件后重跑，即得真实 P/R/F1。\n")
    else:
        report(evaluate(defects, hit_ids, fp_list),
               f"{os.path.basename(args.results)}（命中{len(hit_ids)}，误报{len(fp_list)}）")


if __name__ == "__main__":
    main()
