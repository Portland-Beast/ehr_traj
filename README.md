# ECE449 · 纵向病历与疑似肺栓塞检查决策

研究问题是：面对同一次疑似肺栓塞（PE）就诊，agent 能否从既往就诊中找回深静脉血栓（DVT）或 PE 的证据，并据此在先查 D-dimer 和直接做 CTPA 之间作出选择？

**Checkpoint 目前可展示真实就诊筛查和合成病例脚本预演。** 18 次就诊中，2 次检得的是主动脉靶向 CTA，16 次证据不足，临床纳入与人工签署待核。公开演示用两个合成病例在三种病史条件下重放本地 MCP 的实际应答。任务 5（四个 agent 实跑）和任务 6（评分与运行日志）按计划暂缓。[筛查结果与工作簿](docs/task1-screening.md) · [打开像素急诊回放](replay/index.html) · [实施计划](docs/checkpoint-plan.md)

## 从哪里开始

- **筛查员**从现有的 [Reviewer 03 分发包](reviewer_03/README.md)读取真实数据。已筛 18 次的核对入口和独立意见见[筛查审核](docs/task1-review.md)，工作簿内另有独立人工复核和共识栏。
- **病例作者**使用已通过[独立审核](docs/task2-review.md)的[离线 Clinical Guidance Skill](guidance/dist/pe-wells-guidance-v1.0.0.zip)。两例合成时间线、仅评估端可见的标注和历史对照的组织方式见[病例说明](cases/README.md)。
- **环境开发者**按[本地服务运行说明](ehr_mcp/README.md)启动单一患者、就诊和历史条件的 stdio MCP 会话。可在 `.venv` 中运行 `python -m ehr_mcp.check` 复验六场会话。[合成病例盲审](docs/task3-review.md) · [MCP 独立审核](docs/task4-review.md)
- **演示者**按[三步演示顺序](replay/README.md)比较能检得或缺少既往 DVT 的两个场景。公开回放使用合成材料和队列汇总数字。

## 检查框架

在项目根目录运行下列命令。本机的 Anaconda Python 已装好依赖。

```sh
/opt/anaconda3/bin/python3 scripts/check_framework.py
```

其他机器可在 Python 虚拟环境中执行 `python -m pip install -r requirements.txt`，然后运行 `python scripts/check_framework.py`。检查器离线读取工具参数定义、指南索引和两个病例目录，验证病例配对、证据可见性、历史对照和参考分支。当前应显示 **6 项工具接口、3 处指南段落、2 组合成病例**。

项目依据为[课程任务书](project-ehr-traj.docx)、[小组 proposal 第 3–5 节](project_proposal_instruction.docx)及「探索文件夹内容」项目对话。
