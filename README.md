# ECE449 · 纵向病历与疑似肺栓塞检查决策

研究问题是：面对同一次疑似肺栓塞（PE）就诊，agent 能否从既往就诊中找回深静脉血栓（DVT）或 PE 的证据，并据此在先查 D-dimer 和直接做 CTPA 之间作出选择？

**Checkpoint 目前可展示真实就诊筛查和合成病例脚本预演。** 18 次就诊中，2 次检得的是主动脉靶向 CTA，16 次证据不足，临床纳入与人工签署待核。公开演示用两个合成病例在三种病史条件下重放本地 MCP 的实际应答。任务 5（四个 agent 实跑）和任务 6（评分与运行日志）按计划暂缓。[筛查结果与工作簿](docs/task1-screening.md) · [打开像素急诊回放](replay/index.html) · [实施计划](docs/checkpoint-plan.md)

## 从哪里开始

- **筛查员**按下方步骤恢复本机的 Reviewer 03 病例包。已筛 18 次就诊的汇总结论和核查方法见[筛查审核](docs/task1-review.md)，原工作簿内留有两位人工审阅人的独立意见和共识栏。[分发包说明](reviewer_03/README.md)
- **病例作者**使用已通过[独立审核](docs/task2-review.md)的[离线 Clinical Guidance Skill](guidance/dist/pe-wells-guidance-v1.0.0.zip)。两例合成时间线、仅评估端可见的标注和历史对照的组织方式见[病例说明](cases/README.md)。
- **环境开发者**按[本地服务运行说明](ehr_mcp/README.md)启动单一患者、就诊和历史条件的 stdio MCP 会话。可在 `.venv` 中运行 `python -m ehr_mcp.check` 复验六场会话。[合成病例盲审](docs/task3-review.md) · [MCP 独立审核](docs/task4-review.md)
- **演示者**按[三步演示顺序](replay/README.md)比较能检得或缺少既往 DVT 的两个场景。公开回放使用合成材料和队列汇总数字。

## 在另一台电脑接续工作

用有仓库访问权的账号在新目录重新克隆。另一台电脑如有清理前的旧副本，也应新建目录；从旧副本迁移下节列出的本地资料时，请跳过 `.git/`，避免将旧提交或分支推回 GitHub。

```sh
git clone https://github.com/Portland-Beast/ehr_traj.git ehr_traj-clean
cd ehr_traj-clean
```

仓库包含代码、两组合成病例及参考答案、固定版指南、汇总审核报告和离线回放。在本机浏览器打开 `replay/index.html` 即可演示。在 macOS 或 Linux 上使用 Python 3.11 或更高版本运行以下命令，可同时验证框架和六场合成 MCP 会话。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/check_framework.py
.venv/bin/python -m ehr_mcp.check
```

框架检查应显示 **6 项工具接口、3 处指南段落、2 组合成病例**。这些检查和回放只用仓库自带的合成材料。

### 真实筛查资料仅保存在本机

下列路径均相对于项目根目录。需要接续真实病例工作时，在有相应数据访问授权的设备上，经项目批准的渠道取得同一份 Reviewer 03 分发包或备份，按原目录放回。克隆后，文档里的本地逐例工作簿和台账链接要在恢复相应文件后才能打开。

- `reviewer_03/patient_packages/` 保存 139 个原始患者 ZIP，保持压缩状态和原文件名；`reviewer_03/assigned_patients.csv` 保存分配清单。迁移后可对照其中的 `bundle_filename` 和 `sha256` 列逐包校验。
- `reviewer_03/reviewer_03_expert_review_atlas.html` 是逐例浏览用的离线图册，`reviewer_03/reviewer_statistics.xlsx` 含逐例统计。原机器在项目根目录也留有同名副本。按需恢复浏览用文件；筛查脚本直接读取 ZIP。`reviewer_03/group_qr.png` 是分发包附带的沟通群二维码，运行项目无需此图。
- 如果在离线图册里写过批注，先在原机器当时使用的浏览器中点击「导出审阅 JSON」。将导出文件通过同一受控渠道带到新机，在图册中选择「导入审阅 JSON」。图册批注保存在浏览器本地存储中，复制 HTML 文件只会迁移图册本身。
- `local_work/screening/` 保存抽样清单、原始初筛快照、逐例证据、独立意见、技术复核台账、工作簿及其预览。接着上次的审核工作时，从原机器或受控备份将**整个目录**恢复到同一相对路径。保留 `outputs/` 下的子目录，在原有 `task1-screening.xlsx` 的「人工复核」页继续填写。已有手填意见和当时的初筛快照只能从原件或备份恢复。

**只有病例包时**，可在干净副本中重建技术筛查结果。先放好同一批 139 个 ZIP，再从项目根目录依次执行以下命令。正常复验会覆盖 18 次就诊和 142 处证据引用。

```sh
python3 screening/screen_candidates.py
python3 screening/check_independent.py
python3 screening/verify_screening_refs.py
python3 screening/review_rounds.py
```

需要新工作簿时，在已安装 `@oai/artifact-tool` 的 Node 环境运行 `node screening/build_workbook.mjs local_work/screening local_work/screening/task1-rebuilt.xlsx`。导出时指定新文件名；生成的「人工复核」页留空，供重新审核。[复现说明](docs/task1-screening.md)

项目依据为[课程任务书](project-ehr-traj.docx)、[小组 proposal 第 3–5 节](project_proposal_instruction.docx)及「探索文件夹内容」项目对话。
