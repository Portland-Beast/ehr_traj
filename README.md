# ECE449 · 纵向病历与疑似肺栓塞检查决策

## Expected Progress 真实数据成果入口（2026-12-09）

本轮新增可复现的真实患者轨迹构建、带审计日志的标注 agent 工具和阶段报告生成器。[构建与运行说明](docs/expected-progress.md) · [本地阶段报告](local_work/checkpoint/index.html) · [S11 完整轨迹](local_work/checkpoint/trajectories/S11/index.html)。真实逐例材料仅在已恢复原始包及本地产物的授权设备上可用，不随 Git 分发。

阶段节点与正式评分题分开：研究范围仍是疑似 PE 的下一项检查，首次目标医嘱、完整参考分支及双人临床共识尚待核验。真实标注工作流不等于已完成四个 agent 的正式历史对照实验。

研究问题是：面对同一次疑似肺栓塞（PE）就诊，agent 能否从既往就诊中找回深静脉血栓（DVT）或 PE 的证据，并据此在先查 D-dimer 和直接做 CTPA 之间作出选择？

## 2026 年 12 月 1 日进度

- **任务 1 · 真实病例筛查。** 已从 139 个患者包中抽取 18 次就诊，完成两轮技术复核并回查 142 处证据。8 次 D-dimer 候选和 8 次疑似直接 CTPA 候选均缺少可唯一定位的首次目标医嘱，另有 2 次因检得主动脉靶向 CTA 排除。可直接纳入正式测试集的就诊为 **0 次**。下一步由两位审阅人核对原始申请、开单时间和当时可见的证据，再记录共识。[筛查汇总](docs/task1-screening.md)
- **任务 2–4 · 指南、病例和模拟病历环境。** 已固定 NICE 指南版本，并用两组合成病例在完整病史、仅本次就诊和等长无关病史三种条件下验证了六场 MCP 会话。[指南审核](docs/task2-review.md) · [环境审核](docs/task4-review.md)
- **任务 7 · 像素医院。** 真实就诊已跑通病历检索、查阅指南、提交和回放。截至当日，本机记录了 3 场已完成、2 场中断、6 场等待接入。真实病例的观察截止点暂取首次可定位的筛查检查；等长无关病史对照仍待逐例审核匹配材料。[直播与回放审核](docs/task7-review.md) · [对照材料](ehr_mcp/history-control.md)
- **任务 5、6 · 四个 agent 实跑与评分。** 按计划暂缓。12 月 2 日 checkpoint 可展示真实病例的筛查过程与接诊回放，并用合成病例演示既往 DVT 证据如何改变检查选择。[实施计划](docs/checkpoint-plan.md)

## 本机演示

**像素医院可直播 agent 对真实 MIMIC 就诊的 MCP 调用，并保存整场回看。** 在本机运行 `.venv/bin/python -m replay.live` 后，从已核对的 18 次就诊中选一例创建会话。页面提供接诊 Skill 和本场专用的 MCP 配置。[本机实时诊室](http://127.0.0.1:8765/) · [连接与回看说明](replay/README.md)

## 从哪里开始

- **筛查员**按下方步骤恢复本机的 Reviewer 03 病例包。已筛 18 次就诊的汇总结论和核查方法见[筛查审核](docs/task1-review.md)，原工作簿内留有两位人工审阅人的独立意见和共识栏。[分发包说明](reviewer_03/README.md)
- **病例作者**使用固定版 NICE 离线指南。任务 3 的两例合成时间线、参考答案和历史对照保留为技术测试材料。[指南审核](docs/task2-review.md) · [离线指南包](guidance/dist/pe-wells-guidance-v1.0.0.zip) · [病例格式](cases/README.md)
- **环境开发者**按[本地服务运行说明](ehr_mcp/README.md)启动单一患者、就诊和历史条件的 stdio MCP 会话。可在 `.venv` 中运行 `python -m ehr_mcp.check` 复验六场会话。[合成病例盲审](docs/task3-review.md) · [MCP 独立审核](docs/task4-review.md)
- **病例审阅人**可在实时诊室观察客户端的工具请求与应答，也可在静态阅档中核查原表记录、时间和证据缺口。公开展示可使用筛查汇总。逐例页面及截图留在获授权环境内。[本地回放说明](replay/README.md) · [筛查汇总](docs/task1-screening.md)

## 在另一台电脑接续工作

用有仓库访问权的账号在新目录重新克隆。另一台电脑如有清理前的旧副本，也应新建目录；从旧副本迁移下节列出的本地资料时，请跳过 `.git/`，避免将旧提交或分支推回 GitHub。

```sh
git clone https://github.com/Portland-Beast/ehr_traj.git ehr_traj-clean
cd ehr_traj-clean
```

新克隆带有回放界面、生成器、固定版指南、汇总报告和两组技术测试材料。真实逐例数据包及其截图仅在获授权的本机保存。要看真实就诊，请先按下节恢复资料并生成回放。单独检查任务 3、4 时，在 macOS 或 Linux 上用 Python 3.11 或更高版本运行以下命令。

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/check_framework.py
.venv/bin/python -m ehr_mcp.check
```

框架检查应显示 **6 项工具接口、3 处指南段落、2 组合成病例**，随后复验六场合成 MCP 测试会话。运行这些技术检查无需真实病例包。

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

**恢复像素医院。** 放好原始病例包及上述技术筛查结果后，从项目根目录运行下列命令，再打开[本机实时诊室](http://127.0.0.1:8765/)。生成的 `local_work/real-replay/cases.js` 含逐例资料，由 Git 忽略。在另一台获授权电脑上可用相同输入重新生成。

```sh
python3 -m replay.build_real
.venv/bin/python -m replay.live
```

以往的真实接诊事件保存在 `local_work/live/runs.sqlite3`。如需接着回看，请额外迁移该数据库的一致快照。真实病例、运行日志和逐例截图只在获授权设备之间迁移。[备份与恢复](replay/README.md)

真实病例 MCP 从本机原始包检索观察边界前已可用的测量和报告全文。新电脑恢复病例包后，新建「完整病史」会话即可使用。若另行准备过等长无关病史对照，其审阅清单和来源归档位于仅本机保存的 `local_work/history-controls/`，也需按原路径迁移。[真实病历工具说明](ehr_mcp/README.md) · [对照材料](ehr_mcp/history-control.md)

项目依据为[课程任务书](project-ehr-traj.docx)、[小组 proposal 第 3–5 节](project_proposal_instruction.docx)及「探索文件夹内容」项目对话。
