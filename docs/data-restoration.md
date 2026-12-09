# 数据恢复与换机

本页保留病例包、筛查资料和旧接诊环境的恢复细节。所有命令均从项目根目录运行。当前阶段成果与运行入口见[项目 README](../README.md)。

## 恢复已封存的真实演示

工作台的真实标注演示读取获授权的本地 `local_work/checkpoint/`，至少需要：

- `annotation/checkpoint-real-01/` 的 manifest、实际调用日志、模型输出、receipt 和 delivery-manifest。
- `decisions.json`、`reviews/final-audit.json`。
- `trajectories/` 下四个演示患者的原版轨迹 JSON，以及需要核查时使用的来源、事件和校验文件。

应从同一次受控备份恢复这些文件，保持原始字节；接口会核验封存哈希。只看归档演示无需再次运行模型。公共 GitHub 仓库不包含这些资料，单独克隆不能还原真实病例画面。启动方式见[工作台说明](../replay/README.md)。

## 重建与封存文件分开

重新导出轨迹请使用 `--output local_work/trajectory-rebuild` 等独立目录。直接重建到原 `local_work/checkpoint/trajectories/` 会改变归档文件及校验值，影响旧演示；已有封存日志、参考状态和审核记录不应由重建覆盖。

全量来源数据库 `local_work/trajectory/records.sqlite3` 可迁移，或在缺失时通过 `python -m trajectory ingest` 从授权分配包新建；已有数据库拒绝覆盖。探索病例绑定还需要受控的 `local_work/exploration/cases.json`。技术审阅包另依赖 `local_work/pe-reassessment/pilot-review-config.json`；它是私有配置，不能在公共源码中补写真实绑定。

## 恢复原始病例与实时接诊环境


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

需要新工作簿时，在已安装 `@oai/artifact-tool` 的 Node 环境运行 `node screening/build_workbook.mjs local_work/screening local_work/screening/task1-rebuilt.xlsx`。导出时指定新文件名；生成的「人工复核」页留空，供重新审核。[复现说明](task1-screening.md)

**恢复像素医院。** 放好原始病例包及上述技术筛查结果后，从项目根目录运行下列命令，再打开[本机实时诊室](http://127.0.0.1:8765/)。生成的 `local_work/real-replay/cases.js` 含逐例资料，由 Git 忽略。在另一台获授权电脑上可用相同输入重新生成。

```sh
python3 -m replay.build_real
.venv/bin/python -m replay.live
```

以往的真实接诊事件保存在 `local_work/live/runs.sqlite3`。如需接着回看，请额外迁移该数据库的一致快照。真实病例、运行日志和逐例截图只在获授权设备之间迁移。[备份与恢复](../replay/README.md)

真实病例 MCP 从本机原始包检索观察边界前已可用的测量和报告全文。新电脑恢复病例包后，新建「完整病史」会话即可使用。若另行准备过等长无关病史对照，其审阅清单和来源归档位于仅本机保存的 `local_work/history-controls/`，也需按原路径迁移。[真实病历工具说明](../ehr_mcp/README.md) · [对照材料](../ehr_mcp/history-control.md)

项目依据为[课程任务书](../project-ehr-traj.docx)、[小组 proposal 第 3–5 节](../project_proposal_instruction.docx)及「探索文件夹内容」项目对话。
