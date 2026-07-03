# OntRAG
Domain-ontology-driven GraphRAG for MLPS (等保2.0) report quality auditing | 基于领域本体的等保报告质量审核框架

**基于领域本体的 GraphRAG 网络安全等级保护报告质量审核框架**

*A Domain-Ontology-Driven GraphRAG Framework for Multi-Level Protection Scheme (MLPS) Report Quality Auditing*

> 本仓库为论文《OntRAG：基于领域本体的GraphRAG网络安全等级保护报告质量审核框架》（投稿《计算机科学与探索》）的配套代码、本体文件与可复现实验脚本。

---

## 简介

OntRAG 在 [LightRAG](https://github.com/HKUDS/LightRAG) 基础上引入等保 2.0 领域本体约束，针对垂直领域 GraphRAG 的三个核心挑战提供解决方案：

1. **实体类型漂移** —— 小型 LLM 抽取时回退到通用类型（Organization/Artifact 等）。OntRAG 通过**显式禁止型 Prompt** + **OntoKG 后置全局类型对齐**抑制漂移。
2. **基于本体的规则审核缺失** —— 通过 **8 条 SWRL 规则的级联双速检测引擎**（快速图模式匹配 + LLM 上下文复核）检测跨章节矛盾、依赖链缺陷、高风险判例等隐性问题。
3. **提取-检测耦合** —— 通过**三层解耦架构**使约 89% 的本体变更无需重新提取文档。

---

## 仓库结构

```
OntRAG/
├── ontology/                       # 等保 2.0 领域本体（MLPS-Onto）
│   ├── security_evaluation.owl.ttl   # OWL2 本体文件（53 类 / 48 关系 / 8 条 SWRL）
│   └── README.md                     # 本体类层次与关系说明
├── prompts/                        # 实体抽取 Prompt 的配置变体（实验 E1 用）
│   ├── b2_lightrag_default.txt       # B2：LightRAG 原版英文 Prompt
│   ├── b3_positive_only.txt          # B3：中文等保正向类型约束（无禁止列表）
│   └── b5_full.txt                   # B5：显式禁止 Prompt（完整配置）
├── reasoning/                      # 规则检测引擎
│   ├── reasoning.py                  # 8 条规则的图模式匹配实现
│   └── reasoning_R3_extended_patterns.py  # R3 高危关键词扩词补丁
├── scripts/                        # 实验脚本（可端到端运行）
│   ├── entity_stats.py               # E1：实体类型 ETA/TDR 统计
│   ├── e2_gold_builder.py            # E2：从报告构建 A 类金标准
│   ├── e2_gold_annotate.py           # E2：高危三分类预标注
│   └── e2_eval.py                    # E2：R3 P/R/F1 + 级联 s/v 评测
├── results/                        # 实验结果（聚合统计，不含原文）
│   ├── e1_entity_quality.csv         # 表6-2 四配置消融数据
│   └── e2_r3_detection.csv           # 表6-3 R3 级联检测数据
├── demo/                           # 端到端可复现示例
│   ├── synthetic_report.docx         # 合成示例报告（非真实数据）
│   └── run_demo.py                   # 一键复现脚本
├── requirements.txt
└── README.md
```

---

## 数据合规声明

⚠️ **本仓库不包含任何真实等保测评报告及其衍生数据。**

论文实验所用的 35 份等保测评报告涉及被测单位的网络安全敏感信息，**原始报告、知识图谱存储（rag_storage）、金标准中的原文片段均不公开**。本仓库仅提供：

- 领域本体文件（不含任何被测系统信息）；
- 抽取 Prompt 与实验脚本（算法逻辑，不含数据）；
- 逐报告的**聚合统计结果**（ETA/TDR、P/R/F1 等指标，不可反推原文）；
- 一份**人工构造的合成示例报告**（`demo/`），用于端到端复现验证。

如需在真实等保报告上复现，请使用您自有的、经合规授权的测评报告数据。

---

## 环境与依赖

- Python 3.14
- LightRAG（参见 `requirements.txt` ）
- LLM：DeepSeek V4 Flash API（OpenAI 兼容接口）或其他兼容模型
- Embedding：Ollama 部署 `nomic-embed-text`（768 维，`num_ctx=8192`）

```bash
pip install -r requirements.txt
# 配置 LLM/Embedding（参见 .env.example）
cp .env.example .env   # 填入 API Key 与 Ollama 地址
```

---

## 快速复现

### 1. 端到端示例（合成数据）

```bash
python demo/run_demo.py
# 对 demo/synthetic_report.docx 执行：本体注入抽取 → OntoKG 对齐 → 8 条规则检测
```

### 2. 实验 E1：实体抽取质量（表6-2）

```bash
python scripts/entity_stats.py --graphml <your_rag_storage>/graph_chunk_entity_relation.graphml
# 输出各配置的 ETA / TDR / 类型分布
```

### 3. 实验 E2：R3 高危判例检测（表6-3）

```bash
python scripts/e2_gold_builder.py     # 从报告 docx 构建金标准
python scripts/e2_gold_annotate.py    # 高危三分类预标注（供专家复核）
python scripts/e2_eval.py             # P/R/F1 + 级联特异度 s / 敏感度 v
```

---

## 核心机制对应论文章节

| 机制 | 代码 | 论文章节 |
|------|------|---------|
| 显式禁止 Prompt | `prompts/b5_full.txt` | 4.2.2 |
| OntoKG 后置对齐 | `reasoning/`（`_align_entity_types`） | 4.2.3 |
| 8 条 SWRL 规则 | `reasoning/reasoning.py` | 4.4.1 |
| R3 LLM 复核 | `reasoning/reasoning.py` | 4.4.2 |
| 三层解耦 | 架构设计 | 4.5 |

---

## 主要实验结果

| 指标 | 结果 |
|------|------|
| 实体类型准确率（ETA） | 99.93%（基线 LightRAG 0%） |
| R3 检测精确率 | 快筛约 0.31 → 级联复核后接近 1.00 |
| R3 检测召回率 | 约 0.95 |
| 文档隔离准确率 | 100% |
| 本体变更免重索引比例 | 约 89% |

> 实验基于 35 份真实等保测评报告（5 份专家标注子集），详见论文第 6 章。

---

## 引用

```bibtex
@article{ontrag2026,
  title   = {OntRAG: A Domain-Ontology-Driven GraphRAG Framework for MLPS Report Quality Auditing},
  author  = {〔待填：作者〕},
  journal = {计算机科学与探索 (Journal of Frontiers of Computer Science and Technology)},
  year    = {2026},
  note    = {Under review}
}
```

---

## 许可证

本仓库当前处于论文同行评议阶段，**暂未授予公开许可证**（保留所有权利 / All Rights Reserved）。
代码与本体仅供审稿人复现论文实验之用，正式开源许可证将在论文录用后随版本一并发布。
如需在此之前使用，请通过论文通讯方式联系作者。

## 致谢

本框架基于 [LightRAG](https://github.com/HKUDS/LightRAG) 构建。等保领域本体依据 GB/T 22239-2019、GB/T 28448-2019 及公网安〔2025〕2391 号等标准文件构建。
