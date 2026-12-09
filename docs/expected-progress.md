# Expected Progress：真实轨迹、决策点和 agent 工作流

本轮目标是至少一条真实纵向轨迹、3–5 个可能受历史影响的临床决策点，以及至少一次真实 agent 执行。主问题维持本组 proposal 的疑似 PE 下一项检查。阶段展示不等于已完成正式 benchmark、双人临床审核或历史增益实验。

## 本地成果入口

在恢复获授权的 Reviewer 03 原始包及本地筛查清单后使用。真实逐例输出均由 Git 忽略，不随仓库分发。

完整报告还依赖全量来源数据库 `local_work/trajectory/records.sqlite3`、真实筛查输出，以及 `local_work/exploration/cases.json` 的已核对探索名单。数据库未恢复时，用 `python -m trajectory ingest` 从同批分配包新建（已有数据库拒绝覆盖）；探索名单按[数据恢复说明](data-restoration.md)和[全量复查说明](pe-reassessment.md)恢复所需输入，再运行 `screening.prepare_exploration` 生成，或从受控备份恢复。PE-R036 的患者绑定必须来自该固定名单，不能手填为其他患者。复现既有结果需迁移同批原包、运行日志和独立审阅记录；新 agent 运行与审核可能产生不同结果。

- [阶段报告](../local_work/checkpoint/index.html)：节点、真实执行证据、独立复核及限制。
- [S11 纵向轨迹](../local_work/checkpoint/trajectories/S11/index.html)：全部可识别就诊、文书及结构化事件抽样。
- [轨迹来源校验](../local_work/checkpoint/trajectories/S11/check.json)。
- [原始 agent 输出](../local_work/checkpoint/annotation/checkpoint-real-01/output.json)。
- [实际工具调用日志](../local_work/checkpoint/annotation/checkpoint-real-01/calls.jsonl)。
- [独立核验后的节点](../local_work/checkpoint/decisions.json)。
- [基线及输入版本](../local_work/checkpoint/baseline.json)。

S11 的范围是提供患者包内全部可识别就诊，不能理解为患者所有院外经历。结构化页面是明示的首末抽样，全部临床事件位于 `events.jsonl.gz`。`sources.jsonl.gz` 逐行保留受限原始值、标识及日期，仅供本地授权核查，禁止当作公开样例或评测 agent 的直接输入。

## 构建与复验

从项目根目录运行。轨迹重建使用独立目录，不覆盖工作台正在校验的封存演示：

```sh
.venv/bin/python -m checkpoint.baseline
for case_alias in S11 S09 S10 PE-R036; do
  .venv/bin/python -m trajectory build --case "$case_alias" --output local_work/trajectory-rebuild
  .venv/bin/python -m trajectory check --case "$case_alias" --output local_work/trajectory-rebuild
done
```

构建器输出 `trajectory.json`、`index.html`、`events.jsonl.gz` 和 `sources.jsonl.gz`。独立校验器重新读取原包，核查来源原值、覆盖、去重、时间精度、可用时刻、归属及页面链接，并保存 `check.json`。

完整轨迹属于回顾性研究视图。`availability_verified` 只表达发布时间是否有依据，不表达在某个决策点必定可读。`trajectory.builder.decision_events` 要求记录满足发生时间不晚于可用时间、可用时间不晚于模拟时钟，且严格早于指定截止；未知发布时间不进入严格视图。

## 真实标注 agent 的复现方法

`annotation` 是审计型 CLI harness，复用真实 MCP 的会话和投影逻辑；本次 annotation 演示的传输方式是 CLI，不宣称这场运行通过 stdio MCP 客户端。正式评测仍使用原 MCP 接口。

先由一个真实 Codex agent 读取 `annotation/__main__.py` 中的任务与工具，再自主执行。以下是工具调用方式，不是生成模型答案的固定脚本：

```sh
.venv/bin/python -m annotation start --run new-annotation-run
.venv/bin/python -m annotation call --run new-annotation-run --case S09 --tool read_current --args '{}'
.venv/bin/python -m annotation call --run new-annotation-run --case S09 --tool search_history --args '{"query":"DVT"}'
.venv/bin/python -m annotation call --run new-annotation-run --case S09 --tool lookup_guidance --args '{"query":"NG158-1.1.17-T2"}'
```

agent 应根据实际搜索结果调用 `read_record`，阅读支持原文并继续检索。可对 S09、S10、PE-R036 调用 `read_anchor` 回顾筛查检查，但该输出标记 `retrospective_only`，禁止成为评测输入。每次查询明确使用严格投影并在观察代理边界读取；它不是已验证的真实首单。

最终由模型撰写节点 JSON，再调用 `finish --run <新运行名> --output <模型输出文件>`。校验器要求历史原文已实际读取、指南已取回、节点字段齐备，且未审核参考选择为空。实现或指南变化后必须新建运行。旧运行和收件文件保持原样。

### 独立审核的可复现入口

由未承担该次模型标注的审阅人或独立 agent，基于封存运行准备审核草案：

```sh
.venv/bin/python -m checkpoint.review --run checkpoint-real-01 --prepare local_work/checkpoint/review-draft.json --replay
```

该命令只复核取回记录、字符偏移、原始来源行、包哈希、时间及指南，并补充轨迹就诊映射；所有节点仍为 `proposed`，不会自动批准或伪造临床审核。输出文件已存在时拒绝覆盖，另选新文件名。

独立审核者需逐点判断检查意图、历史证据的肯否/时态、潜在影响、指南匹配及缺口；对支持阶段展示的节点，在审核副本记录 `review`（审核者、方法、结论、限制），显式改为 `supported_for_demo`，参考选择继续为空。未经审核者确认的条目不得升级。

已有封存演示仅核验现存 `local_work/checkpoint/decisions.json`，不得用新审核副本覆盖它。新运行的审核结果先保存在独立文件或工作区，通过 `--verify <新文件路径>` 复验，准备新的完整交付时再单独封存。原模型输出始终保持不变。当前归档的技术复验使用：

```sh
.venv/bin/python -m checkpoint.review --run checkpoint-real-01 --verify local_work/checkpoint/decisions.json --replay
```

本次独立审核及逐例说明已归档在 `reviews/p2.json`、`p3.json`；通用复验代码在仓库的 `checkpoint/review.py`。人工/独立 agent 的语义判断是明确的复现步骤，不能由技术断言代替。换机需迁移受控审阅记录，或对新运行重新开展独立审核。

运行身份记录为实际 Codex 协作 agent。工具未暴露底层精确模型版本，因此保存为未知，不补写为某个已知版本。本次的真实推理和工具选择来自运行 agent，Python 工具只检索、记录和验证，不能替代模型。

## 节点与复核

三个状态分别为模型提议 `proposed`、原文支持的阶段节点 `supported_for_demo`、正式审核后的题目 `benchmark_ready`。历史证据、指南依据、实际经过、参考选择和不确定性分开保存。

每个阶段由未承担该阶段实现或标注的另一 agent 复核。`local_work/checkpoint/reviews/` 保存发现、修正和最终结论。agent 技术复核不等于两位临床审阅人签署，不得在报告中混称。

## 汇总报告

以下命令用于审核后生成阶段报告。它会更新 `local_work/checkpoint/` 中的报告和交付指纹；仅回看既有封存演示时无需运行。已有归档应先保留一致备份，新的交付需要独立审核并生成对应的新封存记录，不应把新生成文件混入旧审计版本。

完成真实标注和独立节点审核、生成 `decisions.json` 后运行：

```sh
.venv/bin/python -m checkpoint.report --run checkpoint-real-01
```

该命令读取实际产物生成报告和交付版本指纹；不生成模型答案、不伪造审核、不自动把候选升级为正式题目。

## 尚待完成的最终研究任务

核实首次目标医嘱、当前 Wells 条目、适用性和双人共识；冻结参考题及指南；按患者划分；统一四个 agent 配置和预算；开展完整病史、仅本次、等长无关病史的同题配对实验，报告临床决策、指南一致性、历史增益、效率、安全与失败案例。不能从阶段展示推断历史提高了准确率或必然改变推荐分支。
