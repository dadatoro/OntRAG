# OntRAG 仓库状态与发布检查清单

> 当前状态：本目录 `OntRAG_repo/` 已按返修稿提交版整理，可用于匿名镜像或私有仓库上传。
> 双盲匿名链接：`https://anonymous.4open.science/r/OntRAG`；录用后再公开正式仓库地址。
> 双盲评审阶段不要在本文件中写入真实 GitHub 用户名、真实远程地址、真实单位名或可反推作者身份的信息。

---

## 1. 当前已完成状态

| 项目 | 状态 | 说明 |
|---|---|---|
| `reasoning/reasoning.py` | 已就位 | R4/R9 查询名修复版；R3 扩词已并入 `HIGH_RISK_PATTERNS`；规则注册表为 R1/R2/R3/R4/R5/R7/R8/R9 共 8 条。 |
| 历史占位文件 | 已删除 | `reasoning/_PLACEHOLDER_reasoning.py.txt` 当前不存在。 |
| R6 规则 | 已移除 | R6 仅在本体注释中保留 deprecated 说明，论文、图 5、规则注册表均按 8 条规则口径。 |
| `results/` | 已放入返修定稿结果 | `master_experiment_ledger.*` 已采用线上实测口径：R3 扩词 `0.50/0.84/0.63`，R3 复核 `1.00/0.84/0.91`。 |
| R3 脱敏台账 | 已提供 | 见 `results/A类R3金标准_脱敏/`，包含金标准、系统命中映射、线上级联复核留痕等文件。 |
| B 类/构造样本材料 | 已提供 | 见 `results/b_defects_ledger_public.csv` 与 `docs/mutation_testing_protocol.md`。其余 7 条规则按论文口径列为能力边界/后续完整定量评测。 |
| Demo | 已提供 | `demo/run_demo.py` 可离线运行合成报告规则检测，不依赖真实报告。 |

---

## 2. 发布前只需复核的事项

### 2.1 脱敏闸

在 `OntRAG_repo/` 根目录执行。真实单位名模式请在本地私有环境临时填入，不要写回本文件。

```bash
# 真实单位名 / 项目名 / 内部代号兜底扫描：必须无输出
grep -rIl -E "<真实单位名或内部代号模式>" .

# 禁传类型文件扫描：必须无输出
find . -iname "*.graphml" -o -iname "*_注入v1*" -o -iname "*_原始*" -o -iname "*.rar" -o -name "*_实测*.csv"

# .env 不能入库；只允许 .env.example
ls -a | grep -x ".env" && echo "危险：.env 不能入库！" || echo "OK：无 .env"
```

说明：`demo/` 中的 RFC1918 示例 IP（如 `192.168.x.x`）是合成报告虚构内容，可保留；真实报告 IP、单位名、路径和密钥不得出现。

### 2.2 双盲发布策略

投稿评审阶段推荐使用当前匿名链接：

- 正文、回复信和投稿系统说明中保留 `https://anonymous.4open.science/r/OntRAG`。
- 真实 GitHub 仓库保持 Private，或暂不在审稿材料中出现。
- 若匿名镜像重新生成地址，需同步更新正文、回复信、修改说明和打包说明。

录用后再补充真实仓库地址、作者 BibTeX、许可证等公开发布信息。

### 2.3 不要覆盖定稿结果

`results/master_experiment_ledger.md` 与 `results/master_experiment_ledger.csv` 是当前返修定稿口径。若后续重新运行总账生成脚本，必须先确认脚本常量已同步为线上实测口径：

- R3 原关键词：`0.31/0.21/0.25`
- R3 扩展关键词：`0.50/0.84/0.63`
- R3 扩展关键词 + LLM 复核：`1.00/0.84/0.91`

不要用早期离线估计值 `0.95/0.97` 覆盖当前定稿结果。

---

## 3. 上传命令模板

仅在本地私有仓库中填写真实远程地址；审稿材料中只使用匿名链接。

```bash
cd OntRAG_repo

git init
git branch -M main
git add .
git status
git commit -m "Initial commit: OntRAG framework, ontology, scripts, demo, and anonymized aggregate results"

git remote add origin <private-or-anonymous-remote-url>
git push -u origin main
```

若远程已有 README 或初始提交，先确认远程内容是否需要保留，再选择 `git pull --rebase origin main` 或重新建空仓库上传。

---

## 4. 最终自查

- [x] `reasoning.py` 已补齐，历史占位文件已删除。
- [x] 规则数为 8 条，与论文、图 5、表 3-1 一致。
- [x] `results/` 已放入线上实测定稿值，R3 召回为 `0.84`。
- [x] 原始 35 份报告、GraphML 存储、真实金标准原文、注入版 docx、`.env` 未放入仓库。
- [ ] 发布前在本机执行一次脱敏闸扫描。
- [ ] 双盲策略已落实：正文和回复信使用 `https://anonymous.4open.science/r/OntRAG`，不出现真实仓库地址。
