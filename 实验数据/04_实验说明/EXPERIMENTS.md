# OntRAG 实验复现说明（E2 规则检测）

> 本目录为论文《OntRAG》第 6 章实验（E1 实体抽取 + 8 条 SWRL 规则检测）的脚本与聚合数据。
> **审稿专家请先看 [`master_experiment_ledger.md`](master_experiment_ledger.md)** —— 一张表覆盖全部数据点的样本量、P/R/F1、来源与状态。

---

## ⚠️ 数据合规边界

| 公开（在本仓库） | 不公开（仅本地） |
|---|---|
| 全部脚本（算法逻辑） | 35 份真实测评报告原文 |
| 聚合指标、脱敏台账（母本名→母本M1…M8） | `_注入v1.docx`、含真实单位名的台账 |
| GB/T 标准控制点名（公开标准术语） | 不符合项原文、IP、被测单位标识 |
| 合成示例报告（`../demo/`，全虚构） | 知识图谱存储 `rag_storage` |

真实等保测评报告涉及被测单位网络安全敏感信息，依规不公开；本仓库提供逐项聚合统计与可端到端运行的**合成示例**供复现验证。

---

## 一、实验总账（最先看）

```bash
python build_master_ledger.py
```

生成三个**可公开**文件：
- `master_experiment_ledger.md` —— 审稿数据核对总表（15 个数据点）
- `master_experiment_ledger.csv` —— 机读版
- `B类缺陷台账_公开版.csv` —— 脱敏后的注入缺陷台账

每次跑完下方任一实验后重跑本脚本，总账自动刷新（待实测 → 已实测）。

---

## 二、实体抽取质量（E1，表6-2）—— 真实数据

```bash
python entity_stats.py --graphml <rag_storage>/graph_chunk_entity_relation.graphml
```
输出各配置（B2/B3/B5⁻/B5）的 ETA/TDR。完整 OntRAG 实测 ETA=99.93%（残余 9 个 UNKNOWN）。

> 注：`entity_stats.py` 为 E1 统计脚本，随主代码仓库（`reasoning/`、`scripts/` 目录）发布；本 E2 目录聚焦规则检测。表6-2 的聚合结果见 `master_experiment_ledger.md`。

---

## 三、R3 高危判例检测（表6-3）—— 真实数据 + 级联

R3 是唯一在真实报告上样本充足的规则（19 条真高危正样本）。三步：

```bash
# ① 扩词写回 reasoning.py（自动备份；不带路径则打印可粘贴块）
python "A类规则R3、R5、R7、R8/r3_online_retest.py" writeback --reasoning <你的>/reasoning.py

# ② 生成系统命中填写模板（预置19条真高危）
python "A类规则R3、R5、R7、R8/r3_online_retest.py" template

# ③ 真系统跑 R3 后，填好 r3_system_hits.csv，评测出表6-3两行 + 级联 s/v
python "A类规则R3、R5、R7、R8/r3_online_retest.py" eval --hits r3_system_hits.csv
```

金标准 `gold_A_R3_final.csv`（19 条真高危）独立构建自交付级 docx 测评表，不经知识图谱合并，免受跨文档污染。

---

## 四、B 类与 R5/R7/R8 规则（表6-4）—— 构造样本（变异测试）

R1/R2/R4/R5/R7/R8/R9 在真实合格报告中缺乏自然缺陷，采用**变异测试**在 8 份独立母本（不进 35 份图谱、不与 R3 金标准重叠）上注入已知缺陷。

```bash
# ① 注入：在 8 份母本上自动注入已知缺陷，产出 _原始/_注入v1 docx + 缺陷台账
python "B类规则R1、R2、R4、R9/simulate_expert_injection.py"

# ② 真系统对 _注入v1.docx + 3 份纯净对照跑规则检测，按命中填
#    B类规则.../B类系统结果_填写模板.csv

# ③ 评测：比对台账算每规则 + B 类总体 P/R/F1
python "B类规则R1、R2、R4、R9/eval_mother_defects.py" --results <填好的结果.csv>
```

注入手法（最小改动、即时记台账）：
- **R1** 同一指标跨表两处“符合”→翻转其一为“不符合”
- **R2** 同表内 A(安全审计) 依赖 B(访问控制)，翻 B 为“不符合”而 A 仍“符合”
- **R4** 某“符合”项证据追加否定表述，判定仍“符合”
- **R5** 注入“高危不符合项 + 整体结论判符合”
- **R7** 注入“身份鉴别不符合 + 空口令”（真实干净源文本中此类正样本=0）
- **R8** 注入“三级系统 + 等级测评控制点 + 超期日期”
- **R9** 注入业务信息安全级 S > 整体级 G

每条规则配**纯净对照**（3 份母本零注入），系统在其上的任何报警计为误报（FP）。

---

## 五、R7 / R8 真实数据核查

```bash
python "A类规则R3、R5、R7、R8/r7_r8_check.py"
```
证实：干净子集中 R7 真实空口令正样本=0（身份鉴别不符合项均为缺双因素），R8 无日期字段。
故 R7/R8 采用构造样本评测。

> **R8 实现局限（论文已披露）**：当前 R8 检测三级系统是否存在等级测评控制点作为超期提示，
> 尚未解析实际测评日期间隔，精确日期计算留作后续工作。

---

## 六、端到端合成示例（无需真实数据，任何人可复现）

```bash
cd ../demo
python create_synthetic_report.py   # 生成全虚构示例报告
python run_demo.py                   # 解析 → 规则快筛 → 输出检测结果
python inject_b_defects.py           # 构造 B 类缺陷样本 + 真值台账
python eval_b_defects.py --results b_system_results.csv
```

---

## 文件索引

| 文件 | 说明 |
|---|---|
| `build_master_ledger.py` | 统一实验总账生成器（脱敏、可公开） |
| `master_experiment_ledger.md/.csv` | 实验总账（审稿核对用） |
| `B类缺陷台账_公开版.csv` | 脱敏注入缺陷台账 |
| `A类规则R3.../r3_online_retest.py` | R3 扩词写回 + 线上重跑 + s/v |
| `A类规则R3.../r7_r8_check.py` | R7/R8 真实数据核查 |
| `A类规则R3.../gold_A_R3_final.csv` | R3 金标准（19 真高危） |
| `B类规则R1.../simulate_expert_injection.py` | B/R5/R7/R8 缺陷注入 |
| `B类规则R1.../eval_mother_defects.py` | 注入缺陷评测（P/R/F1） |
| `B类规则R1.../B类规则缺陷注入操作手册.md` | 变异测试方法学与口径 |

> 依赖：Python 3.x；`simulate_expert_injection.py` 需 `pip install python-docx`，其余仅标准库。
