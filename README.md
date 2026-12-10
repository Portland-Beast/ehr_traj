# ECE449 · Long-Horizon EHR Benchmark

基于真实纵向电子病历，研究 agent 能否检索既往深静脉血栓（DVT）或肺栓塞（PE）证据，并将其用于本次疑似 PE 的下一项检查决策：先查 D-dimer，还是直接进行 CT 肺动脉造影（CTPA）。项目结合患者轨迹、固定临床指南、标注 agent 和受时间约束的 EHR 工具环境。

本 README 按本轮 **Expected Progress** 展示实际成果，并说明完整工作流尚未完成的部分。进度截至 **2026-12-09**；项目用于回顾性研究与教学。

## 工作台演示视频

录屏时间：2026-12-09 17:28:28。

https://github.com/user-attachments/assets/3858a1ab-2155-4a3b-81cd-3786153c50d6

## 阶段成果概览

- **Trajectory Construction：已完成阶段目标。** 全量探索已摄取 139 位患者、2,093 次就诊、41 张来源表，共 3,415,440 条来源记录；其中已构建并独立核验 4 条真实患者轨迹，合计 67 次就诊、111,825 条来源行、97,376 条临床事件及 384 份文书。
- **Identification of Key Decision Points：已完成阶段目标。** 从真实轨迹识别并复核 3 个不同目标就诊的 PE 检查节点，保存历史证据、时间、指南依据和潜在影响。节点状态为 `supported_for_demo`，尚不是正式评分题。
- **Preliminary Agent Demonstration：已完成阶段目标。** 一次真实 Codex 标注 agent 运行完成 23 次实际工具调用，工具失败 0 次，生成 3 个结构化节点候选；另一个 agent 重放调用并核对原始来源。工作台已接入真实执行回看、节点、轨迹与证据原文。

上述真实产物位于获授权设备的 `local_work/`，不随公共仓库分发。仓库提供通用代码、固定指南、合成测试和聚合说明。阶段成果不能据此推断临床决策准确率、历史信息增益或完整 benchmark 已完成。

## 1. Trajectory Construction：真实纵向轨迹

### 数据结构与组织

```text
Patient
├── Encounter：住院、急诊及关联 ICU 区间
│   └── Event：诊断、检验、用药、操作、影像和文书
│       └── SourceRef：原始表、记录行位置与校验信息
└── Patient-level records：无法唯一归属就诊的记录
```

轨迹以患者为单位关联多次就诊，保存各次就诊的起止时间，并将临床事件按发生时间排列。急诊与随后住院按原始关联组织，避免重复计算就诊；未能唯一归属的资料单列为患者级记录。字典及关联明细保留在来源层，不重复当作临床事件。

每条事件保留发生时间 `event_at`、可用时间 `available_at`、时间精度、来源定位和关联依据。日期级、区间级和未知时间明确标记；原始小数秒不截断。完整轨迹是回顾性研究视图，严格决策视图另要求：

```text
event_at ≤ available_at ≤ simulation_clock
available_at < decision_cutoff
```

未知发布时间的资料不能进入严格决策视图。当前真实节点的截止仍为筛查检查代理，不能称为已核实的首次目标医嘱。

### 已交付内容

主展示轨迹包含提供患者包内全部 15 次可识别就诊；另外三条轨迹用于承载本轮决策点。四条轨迹均已与原始 ZIP 独立核验来源行、事件覆盖、关联、排序及时间规则。

每条轨迹输出：

- `trajectory.json`：患者轨迹结构、就诊、文书及覆盖信息。
- `events.jsonl.gz`：完整临床事件索引。
- `sources.jsonl.gz`：受限原始来源行，仅用于本地核查。
- `index.html`：离线时间线，展示全部就诊、文书和明示的结构化事件抽样。
- `check.json`：来源与时间边界校验结果。

这里的“完整”限于提供的数据包，不代表患者全部院外经历；记录空档不等于期间没有就医。实现见 [`trajectory/`](trajectory/)。

## 2. Identification of Key Decision Points：三个历史相关节点

三个节点均对应真实轨迹中的不同目标就诊，讨论可能受既往记录影响的 PE 检查决策。公共 README 仅概括其问题，不披露逐例临床历史、测量值或原文：

1. **历史证据是否被纳入？** 在本次 PE 检查前的概率评估中，如何找回并核实相关既往病史，避免遗漏历史因素？
2. **纵向信息如何与当前观测结合？** 如何将既往诊疗记录与本次动态观测放在各自时间背景中，形成下一项检查的依据？
3. **不同时间、部位的检查如何解释？** 当前局部检查与既往病史提供不同信息时，如何分别判断其意义，而不以一项记录替代完整评估？

每个节点保存病例与目标就诊索引、时间或时间窗、关键历史证据及原文位置、潜在影响机制、当前证据、指南段落、适用性与例外、实际处置、参考决策状态和审核记录。

节点采用三个状态：`proposed` 表示模型提议；`supported_for_demo` 表示原文支持其阶段展示；`benchmark_ready` 表示已满足正式参考题要求。本轮三个节点属于第二类，参考检查仍为空。**历史可能影响决策，不等于已经证明它改变了检查分支或带来准确率提升。** 具体证据仅在本地工作台与 `local_work/checkpoint/decisions.json` 查看。

## 3. Preliminary Agent Demonstration：真实执行结果

### 已运行的工作流

```text
读取当前观察窗口
→ 回顾筛查检查以定位候选节点
→ 搜索历史病历并阅读支持原文
→ 检索固定指南
→ 输出结构化节点与证据缺口
→ 独立 agent 复核来源、时间和引用
```

本次阶段展示包含一次真实 agent 运行。Codex 协作 agent 执行了 `checkpoint-real-01`。Python harness 负责检索、日志和结构校验；查询选择及候选分析由真实 agent 完成。底层精确模型版本未向工具暴露，已按未知记录。

本次运行使用审计型 **CLI harness**，复用 EHR MCP 会话与投影逻辑；它不是 stdio MCP 客户端运行，也不是最终多模型评测。固定指南来自 [NICE NG158 离线索引](guidance/ng158.json)，涵盖本项目 PE 检查路径所需的三处段落。回顾性锚点仅用于标注定位，不得作为决策时评测输入。

实际结果为 **23 次工具调用、0 次工具失败、3 个模型候选**。参数、返回、模型输出、版本指纹和回执均已保存；独立复核重放全部调用，并核对引用片段、原始来源及指南。工具调用成功不等于临床决策正确。

### 在工作台查看

安装依赖并恢复受控演示产物后，从项目根目录启动：

```sh
.venv/bin/python -m replay.live
```

打开[工作台首页](http://127.0.0.1:8765/)，即可载入 `checkpoint-real-01`。点击「播放回看」，或逐条选择日志。可在同一工作台内查看实际参数、原文和指南，打开三个节点的目标就诊、完整患者轨迹和引用证据。患者级未归属记录单列，不算额外就诊。

该界面回看已封存的真实执行；原日志未单独记录返回时刻，因此只展示实际保存的 23 条调用观测，不补造请求／返回时刻、耗时或 MCP 握手。需要创建和调试 MCP 会话时，打开[实时诊室](http://127.0.0.1:8765/?live=1)。详见[工作台说明](replay/README.md)。

本地证据入口：

- [阶段报告](local_work/checkpoint/index.html)与[最终验收记录](local_work/checkpoint/reviews/final-audit.json)。
- [轨迹目录](local_work/checkpoint/trajectories/)与[主展示时间线](local_work/checkpoint/trajectories/S11/index.html)。
- [审核后的节点](local_work/checkpoint/decisions.json)。
- [实际调用日志](local_work/checkpoint/annotation/checkpoint-real-01/calls.jsonl)、[模型原始输出](local_work/checkpoint/annotation/checkpoint-real-01/output.json)及[运行配置](local_work/checkpoint/annotation/checkpoint-real-01/manifest.json)。

这些链接仅在恢复相应私有文件后有效。只克隆公共仓库无法获得真实病历画面；文件缺失或封存校验不符时，工作台会明确提示。

## 完整工作流进度

```mermaid
flowchart LR
    A[真实 EHR] --> B[摄取与候选筛查]
    B --> C[纵向轨迹构建]
    C --> D[标注 agent]
    G[固定临床指南] --> D
    D --> E[独立 agent 证据复核]
    E --> F[工作台演示与报告]
    E -. 待完成 .-> H[临床双人审核与题集冻结]
    H -. 待完成 .-> I[四 agent 三条件评测与评分]
```

1. **数据摄取与筛查：已实现。** 已建立全量来源库并复查 141 次候选。候选召回、具名医嘱核验和正式病例纳入分别记录；筛查命中不等于可评分题。
2. **轨迹构建：已实现并验证四例。** 通用构建、导出、来源检查和严格时间过滤已运行。全量来源库已摄取，不表示每位患者都已完成展示级轨迹审核。
3. **节点标注：完成初步真实运行。** 规则用于候选召回，agent 检索指南并输出候选，独立 agent 复核三个节点。当前尚非覆盖全部患者的自动标注流程。
4. **Clinical Guidance Skill：PE 检查路径已固定。** 支持指南检索、Wells 条目及适用性讨论；更广泛的治疗任务尚不能沿用这三段内容宣称已有完整覆盖。
5. **模拟 EHR 与 MCP：基础环境可用。** 已实现历史范围、检索、原文分页、时钟、提交和日志，并用两组合成病例、三种病史条件验证六场隔离会话。对照材料及临床动作推进能力仍需逐项验收。
6. **工作台：已接入真实演示。** 23 条调用回看、三个节点、四条轨迹及原文可在站内查看；桌面、手机、刷新和接诊切换已有独立浏览器复核。
7. **正式参考题：待完成。** 本轮三个展示节点均未冻结正式参考选择，首次目标医嘱、完整临床评估及双临床审阅人共识仍需核实。
8. **最终模型比较与评分：待开展。** 计划中的 GPT、Doubao、WorkBuddy、DeepSeek 四个 agent 的统一配置、真实题三条件配对运行、准确率与历史利用增益尚未完成，当前不报告这些指标。

## 当前问题与下一步

- **真实决策截止难以唯一定位。** 现有筛查检查时间不能替代首次因疑似 PE 开立的目标医嘱。下一步回查原始申请、医嘱关联与开单时间，核实后再冻结截止。
- **当前临床证据与适用性不完整。** 部分 Wells 条目、鉴别诊断及影像适用性仍未知；缺失不能当作阴性，也不能从实际检查倒推正确选择。下一步逐项补证并完成双人临床审核。
- **时间与归属存在不确定性。** 某些来源缺独立发布时间或只能按日期、区间定位。严格视图排除无法确认可用性的资料，代理假设单独版本化；后续继续核验时间与就诊关联。
- **实验题集和对照尚未冻结。** 三个阶段节点不足以支持正式准确率比较。下一步先形成 `benchmark_ready` 题集，按患者划分开发／测试，再核验同患者等长无关病史材料。
- **初步运行不能替代最终 benchmark。** 精确模型版本未知，独立 agent 复核也不等于临床双人签署。后续固定模型、harness、指南、工具预算和参考版本，运行完整病史、仅本次、等长无关病史条件，报告决策表现、配对增益、指南一致性、效率、安全及失败案例。

实施顺序是：**核实首单与当前证据 → 双人临床共识 → 冻结题集与对照 → 四 agent 同题配对运行 → 评分和失败分析**。原 proposal 的四 agent checkpoint 承诺尚未全部履行，本轮完成的是上述三项 Expected Progress。

## 安装与复现

### 不依赖真实病历的技术验证

需要 Python 3.11 或更高版本，从项目根目录运行：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python scripts/check_framework.py
.venv/bin/python -m ehr_mcp.check
.venv/bin/python -m ehr_mcp.check_interval
.venv/bin/python -m ehr_mcp.check_source_supplement
```

框架检查覆盖 6 项合成工具接口、3 处指南段落及 2 组合成病例；MCP 验证覆盖两病例与三条件的六场会话。时间区间和补充来源另有针对性测试。这些检查证明技术行为，不证明真实节点的参考答案正确。

### 真实轨迹重建

先按[数据恢复与换机说明](docs/data-restoration.md)恢复授权患者包、分配清单、筛查清单及探索病例绑定。使用独立目录重建，保留原封存演示：

```sh
for case_alias in S11 S09 S10 PE-R036; do
  .venv/bin/python -m trajectory build --case "$case_alias" --output local_work/trajectory-rebuild
  .venv/bin/python -m trajectory check --case "$case_alias" --output local_work/trajectory-rebuild
done
```

全量摄取、真实 agent 新运行、审核草案及报告生成见[详细复现说明](docs/expected-progress.md)。新运行必须由真实 agent 执行并重新审核，不能用脚本填入固定答案；不要覆盖旧日志、审核或封存产物。

## 代码与资料导航

- [`trajectory/`](trajectory/)：全量来源摄取、候选发现、轨迹导出与核验。
- [`screening/`](screening/)：真实候选筛查、医嘱关联和审核包构建。
- [`annotation/`](annotation/)：真实标注 agent 的只读工具、日志及输出校验。
- [`guidance/`](guidance/)：固定临床指南与规则；[`cases/`](cases/)：公开合成技术样例及独立参考标注。
- [`ehr_mcp/`](ehr_mcp/README.md)：受约束的病历环境与 MCP 接口。
- [`replay/`](replay/README.md)：像素工作台、真实调用展示与回放。
- [`checkpoint/`](checkpoint/)：基线、来源复核和阶段报告工具。
- [`docs/`](docs/)：筛查、方法、复现及阶段审核说明；[`reviewer_03/README.md`](reviewer_03/README.md)：原始分发包说明。

真实病例、逐例标注、运行映射、日志与截图保存在被 Git 忽略的本地目录，仅在获授权环境中使用。公共演示使用合成病例，公开仓库保留代码与聚合结论。任务依据为[课程任务书](project-ehr-traj.docx)和[本组 proposal](project_proposal_instruction.docx)。
