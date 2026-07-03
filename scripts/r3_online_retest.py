#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
R3 扩词写回 + 线上重跑评测（取表6-3真值与级联 s/v）
=====================================================
用途：在 Mac 本机（OntRAG 真系统就绪）上，一次性完成：
  ① 把 R3 扩词补丁并入 reasoning.py（可选，自动备份）；
  ② 生成系统命中填写模板（预置19条金标准真高危）；
  ③ 读系统实际命中，算出表6-3的"扩展关键词快筛"与"扩展+LLM复核"两行真值，
     以及级联特异度 s（剔FP率）、敏感度 v（留TP率），替换当前的离线模拟/估计值。

设计原则：评测核心确定可靠（对接现有 gold_A_R3_final.csv 口径）；与真系统的耦合
         只在"系统命中CSV"这一层，你跑完系统导出命中即可，无需脚本直连不稳定的API。

三步用法：
  # 步骤1（可选）：扩词写回 reasoning.py（自动备份 .bak）
  python r3_online_retest.py writeback --reasoning /路径/reasoning.py

  # 步骤2：生成系统命中填写模板（预置19条真高危 + FP占位）
  python r3_online_retest.py template

  # 步骤3：用真系统对5份子集跑R3，把命中填进 r3_system_hits.csv 后评测
  python r3_online_retest.py eval --hits r3_system_hits.csv

依赖：仅标准库。gold_A_R3_final.csv 须与本脚本同目录（或 --gold 指定）。
"""

import os
import csv
import sys
import shutil
import argparse
from datetime import date

BASE = os.path.dirname(os.path.abspath(__file__))
GOLD_DEFAULT = os.path.join(BASE, "gold_A_R3_final.csv")
HITS_DEFAULT = os.path.join(BASE, "r3_system_hits.csv")
PATCH_PATH = os.path.join(BASE, "..", "reasoning_R3扩词补丁.py")  # exp_e2/ 下


# ---------------------------------------------------------------------------
# 读取金标准真高危正样本（R3金标准_高危==是）
# ---------------------------------------------------------------------------
def load_gold_positives(gold_path):
    pos = []
    with open(gold_path, encoding="utf-8-sig") as f:
        for r in csv.DictReader(f):
            if (r.get("R3金标准_高危") or "").strip() == "是":
                pos.append({
                    "id": (r.get("不符合项ID") or "").strip(),
                    "报告": (r.get("报告") or "").strip(),
                    "判例": (r.get("R3金标准_判例") or "").strip(),
                    "原文": (r.get("核查情况-原文") or "").strip(),
                })
    return pos


# ---------------------------------------------------------------------------
# 子命令1：扩词写回 reasoning.py
# ---------------------------------------------------------------------------
def load_extra_patterns():
    """从扩词补丁文件动态载入 EXTRA_PATTERNS。"""
    import importlib.util
    spec = importlib.util.spec_from_file_location("r3patch", PATCH_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return getattr(mod, "EXTRA_PATTERNS", {})


def cmd_writeback(args):
    patch_exists = os.path.exists(PATCH_PATH)
    if not patch_exists:
        print(f"⚠️ 未找到扩词补丁 {PATCH_PATH}")
        return
    extra = load_extra_patterns()
    print(f"扩词补丁载入 {len(extra)} 条 EXTRA_PATTERNS。")

    if not args.reasoning or not os.path.exists(args.reasoning):
        print("\n未提供有效 --reasoning 路径，输出可直接粘贴到 reasoning.py 的代码块：\n")
        print("# ===== R3 扩词：并入 HIGH_RISK_PATTERNS（粘贴到字典定义之后）=====")
        print("HIGH_RISK_PATTERNS.update({")
        for k, v in extra.items():
            print(f"    {k!r}: {v!r},")
        print("})")
        print("\n（原匹配为子串 `pattern in text`，update 即生效，无需改匹配逻辑。）")
        return

    # 就地合并：在 HIGH_RISK_PATTERNS 定义后追加 update 块（自动备份）
    path = args.reasoning
    bak = path + f".bak_{date.today().isoformat()}"
    shutil.copy(path, bak)
    src = open(path, encoding="utf-8").read()

    marker = "# >>> R3_EXTRA_PATTERNS_AUTO_MERGED >>>"
    if marker in src:
        print("reasoning.py 已含扩词合并块，跳过（如需更新请先手动移除旧块）。")
        return

    block = ["\n" + marker,
             "# 由 r3_online_retest.py writeback 自动并入，对接扩词补丁",
             "try:",
             "    HIGH_RISK_PATTERNS",
             "except NameError:",
             "    HIGH_RISK_PATTERNS = {}",
             "HIGH_RISK_PATTERNS.update({"]
    for k, v in extra.items():
        block.append(f"    {k!r}: {v!r},")
    block.append("})")
    block.append("# <<< R3_EXTRA_PATTERNS_AUTO_MERGED <<<\n")

    new = src.rstrip() + "\n" + "\n".join(block)
    tmp = path + ".tmp"
    open(tmp, "w", encoding="utf-8").write(new)
    os.replace(tmp, path)
    print(f"✅ 已并入 {len(extra)} 条扩词到 {path}")
    print(f"   备份：{bak}")
    print("   注意：若 reasoning.py 用正则匹配，请改用补丁文件的 match_high_risk()（含否定护栏）。")


# ---------------------------------------------------------------------------
# 子命令2：生成系统命中填写模板
# ---------------------------------------------------------------------------
def cmd_template(args):
    pos = load_gold_positives(args.gold)
    out = HITS_DEFAULT
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["类型(TP候选/FP)", "金标准ID", "报告", "判例", "原文摘要",
                    "快筛命中(1命中/0未命中)", "LLM复核(保留/剔除)",
                    "# 填写：TP候选行填快筛是否命中+复核结论；系统多报的误报新增FP行"])
        for p in pos:
            w.writerow(["TP候选", p["id"], p["报告"], p["判例"], p["原文"][:50], "", "", ""])
        # FP 占位示例
        w.writerow(["FP", "FP-示例", "（报告名）", "（命中判例）", "（被误命中的原文）",
                    "1", "剔除", "# 系统快筛误命中、应由复核剔除的项，每条一行"])
    print(f"📝 已生成系统命中模板：{out}")
    print(f"   预置 {len(pos)} 条金标准真高危(TP候选)。")
    print("   填写说明：")
    print("   · TP候选行：系统快筛是否命中填1/0；该项经LLM复核保留还是剔除填 保留/剔除")
    print("   · FP行：系统快筛误命中、金标准中非高危的项，每条新增一行（快筛命中=1）")
    print("   填完运行：python r3_online_retest.py eval --hits r3_system_hits.csv")


# ---------------------------------------------------------------------------
# 子命令3：评测，算表6-3两行 + s/v
# ---------------------------------------------------------------------------
def prf(tp, fp, fn):
    p = tp / (tp + fp) if (tp + fp) else 0.0
    r = tp / (tp + fn) if (tp + fn) else 0.0
    f1 = 2 * p * r / (p + r) if (p + r) else 0.0
    return p, r, f1


def cmd_eval(args):
    pos = load_gold_positives(args.gold)
    n_gold = len(pos)
    if not os.path.exists(args.hits):
        print(f"未找到系统命中文件 {args.hits}，请先 python r3_online_retest.py template 并填写。")
        return

    tp_ids, fp_rows = set(), []      # TP候选命中的金标准ID集；FP行列表
    fast_tp = fast_fn = 0
    casc_tp = casc_fn = 0
    fast_fp = casc_fp = 0
    rows = list(csv.reader(open(args.hits, encoding="utf-8-sig")))
    for i, row in enumerate(rows):
        if not row or not row[0].strip() or row[0].strip().startswith("#"):
            continue
        if i == 0:
            continue  # 表头
        typ = row[0].strip()
        hit = (row[5].strip() if len(row) > 5 else "")
        review = (row[6].strip() if len(row) > 6 else "")
        hit1 = hit in ("1", "命中", "是", "yes", "Y")
        kept = review in ("保留", "keep", "TP", "真高危")

        if typ == "TP候选":
            if hit1:
                fast_tp += 1
                if kept:
                    casc_tp += 1
                else:
                    casc_fn += 1   # 快筛命中却被复核误剔 → 伤 v
            else:
                fast_fn += 1
                casc_fn += 1
        elif typ.upper() == "FP":
            fast_fp += 1           # FP 行默认快筛命中
            if kept:
                casc_fp += 1        # 复核未剔除 → 级联FP

    # 表6-3两行
    p_fast, r_fast, f1_fast = prf(fast_tp, fast_fp, fast_fn)
    p_casc, r_casc, f1_casc = prf(casc_tp, casc_fp, casc_fn)
    # 级联 s / v
    s = (fast_fp - casc_fp) / fast_fp if fast_fp else 0.0   # 剔FP率（特异度）
    v = casc_tp / fast_tp if fast_tp else 0.0               # 留TP率（敏感度）

    print("\n" + "=" * 70)
    print("  R3 线上重跑评测结果（替换离线模拟/估计值）")
    print("=" * 70)
    print(f"  金标准真高危正样本：{n_gold} 条")
    print(f"  快筛阶段(扩展关键词)：TP={fast_tp} FP={fast_fp} FN={fast_fn}")
    print(f"  级联(扩词+LLM复核) ：TP={casc_tp} FP={casc_fp} FN={casc_fn}")
    print("-" * 70)
    print(f"  级联特异度 s（剔FP率）= {s:.2f}   敏感度 v（留TP率）= {v:.2f}")
    print("=" * 70)

    print("\n  ★ 表6-3（可直接替换论文当前三行；第一行原关键词为已知对照）：\n")
    print("  | 检测配置 | P↑ | R↑ | F1↑ | 平均延迟 |")
    print("  |----------|------|------|-------|---------|")
    print("  | R3 原关键词（快速筛查） | 0.31 | 0.21 | 0.25 | ~100ms |  ← 已知对照,如有实测请替换")
    print(f"  | R3 扩展关键词（快速筛查） | {p_fast:.2f} | {r_fast:.2f} | {f1_fast:.2f} | ~100ms |")
    print(f"  | **R3 扩展关键词+LLM复核（本方案）** | **{p_casc:.2f}** | **{r_casc:.2f}** | **{f1_casc:.2f}** | ~3.5s |")
    print(f"\n  6.5节分析段可写：复核层剔除快筛误报 s={s:.2f}、保留真高危 v={v:.2f}。")
    print()

    # 写结果csv
    out = os.path.join(BASE, "r3_online_result.csv")
    with open(out, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["配置", "TP", "FP", "FN", "P", "R", "F1", "延迟"])
        w.writerow(["扩展关键词快筛", fast_tp, fast_fp, fast_fn,
                    f"{p_fast:.2f}", f"{r_fast:.2f}", f"{f1_fast:.2f}", "~100ms"])
        w.writerow(["扩展+LLM复核", casc_tp, casc_fp, casc_fn,
                    f"{p_casc:.2f}", f"{r_casc:.2f}", f"{f1_casc:.2f}", "~3.5s"])
        w.writerow(["级联特异度s", "", "", "", f"{s:.2f}", "", "", ""])
        w.writerow(["级联敏感度v", "", "", "", f"{v:.2f}", "", "", ""])
    print(f"  结果已写：{out}\n")


# ---------------------------------------------------------------------------
def main():
    ap = argparse.ArgumentParser(description="R3扩词写回+线上重跑评测")
    sub = ap.add_subparsers(dest="cmd")

    p1 = sub.add_parser("writeback", help="扩词并入reasoning.py")
    p1.add_argument("--reasoning", default=None, help="reasoning.py路径(不填则打印可粘贴块)")

    p2 = sub.add_parser("template", help="生成系统命中填写模板")
    p2.add_argument("--gold", default=GOLD_DEFAULT)

    p3 = sub.add_parser("eval", help="评测算表6-3两行+s/v")
    p3.add_argument("--gold", default=GOLD_DEFAULT)
    p3.add_argument("--hits", default=HITS_DEFAULT)

    args = ap.parse_args()
    if args.cmd == "writeback":
        cmd_writeback(args)
    elif args.cmd == "template":
        cmd_template(args)
    elif args.cmd == "eval":
        cmd_eval(args)
    else:
        ap.print_help()


if __name__ == "__main__":
    main()
