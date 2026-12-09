# 本地 EHR MCP

## 面向像素医院的真实病例会话

在本机实时诊室选定 MIMIC 就诊和病史范围，创建会话并复制新场次的 stdio 配置。七项工具中，`read_current`、`list_history`、`search_history` 与 `read_record` 用于检索证据。`advance_time` 控制病例时钟，`lookup_guidance` 检索固定版指南，`submit_answer` 接收本场作答。实际请求与结果写入本机 SQLite，供直播和回看。[真实病例连接说明](../replay/README.md)

### 查阅冻结窗口内的资料

1. `read_current({})` 给出模拟时间、观察窗末和边界依据。时钟从当次就诊开始。可用 `advance_time({"to_boundary":true})` 查看整个决策窗口，或用 `minutes` 按步推进。记录须同时满足**事件发生时刻 ≤ 可用时刻 ≤ 当前时钟**和**可用时刻 < 观察窗末**。采样早但结果晚到、在边界同刻入库的报告都不发放。
2. `read_current({"source":"hosp/labevents","limit":50})` 查当次全部检验项目。完整病史条件下，`search_history({"query":"*"})` 可遍历同患者其他可见记录，`list_history({})` 列出其就诊别名。若具体就诊无法唯一归属，患者级资料单列为 `unassigned`。仅本次条件下，这些历史资料的目录、搜索和按编号读取都不可用。
3. 两个查询均支持全文关键词、证据编号、原表名 `source`、类别 `category` 和相对**事件时间**的闭区间 `from_time` / `to_time`。类别包括 `measurement`、`note`、`order`、`medication`、`procedure`、`encounter`。例如 `search_history({"query":"DVT","source":"note/radiology","from_time":"T-8760:00:00","to_time":"T+00:00:00"})` 搜索当次就诊前一年内的既往影像报告。省略时间范围即可搜索全部开放年份。
4. 列表每页默认 16 条、最多 100 条。保持原查询，把 `next_offset` 传给下次的 `offset`，直到它为 `null`。每条列出 `event_at`、`available_at`、来源、最多 240 字符的预览及全文长度。带结构的测量同时返回 `measurement`、`value`、`unit`，缺失单位保留为空。按本场返回的 `evidence_id` 调用 `read_record` 可读去标识原文，包括检查指征、所见和结论。全文分页以 Unicode 字符计，默认 4,000、每次最多 8,000。每页 `next_offset` 可用于继续阅读同一条证据。

影像原报告与更正、补记分别使用证据编号。在 `read_record` 的返回中，`addendum_evidence_ids` 指向已经可见的补记，`parent_evidence_id` 指向可见的原报告。调用这些编号可核对原文和修订内容。未来补记只在自己的开放时刻进入查询结果。

### 资料与边界依据

当前 18 次真实就诊使用 `boundary_basis=screening_proxy`，`first_order_at` 为空。研究代理边界来自原始病例中首个可定位的筛查检查。它限定当前回顾性实验可观察的范围，实际首次因疑似 PE 开立的目标医嘱可能更早。若今后的人工复核归档明确提供具体首单及其原表定位，加载器核对同患者、就诊、医嘱和时间后才采用已核实的边界。

来源包括所有标本与项目的常规化验、微生物、门诊测量、急诊和 ICU 观察、入库的影像报告与出院小结、医嘱、给药及转科等。检查原值、限定符和源单位随记录提供。文书保留正文、分段与原有肯否措辞，原始关联键和绝对日期在本机投影时处理。入库时间晚于本次就诊开始的既往报告，会在时钟抵达它的入库时刻后开放。

化验、影像报告等按采样或检查时间与入库时间分别过滤。若源记录先登记、后到标注的事件时刻，两个时间都经过后才开放，`stored_at` 保留原登记相对时刻。日期级结果若能由已记录的日期确定保守上界，则按该上界开放并标注来源。急诊分诊表缺少观测和写入时间，账单编码也缺少可核实的临床可用时刻。完整组和仅本次组直接读取同一份真实病例包，第三组逐例核验同患者材料的无关性与匹配长度。[投影实现](history_sources.py) · [MIMIC 化验时间字段](https://mimic.mit.edu/docs/iv/modules/hosp/labevents.html) · [MIMIC 分诊字段](https://mimic.mit.edu/docs/iv/modules/ed/triage.html) · [等长对照配置](history-control.md)

有本机分发包时，运行 `.venv/bin/python -m ehr_mcp.check_live_session` 可对 18 次真实就诊逐行核对可见记录、原值、文书与时间门。`.venv/bin/python -m ehr_mcp.check_live_stdio` 通过官方 MCP 客户端验证工具返回与保存的日志一致。

## 任务 3、4 的合成测试环境

使用 Python 3.11 或更高版本，在项目根目录创建虚拟环境并运行 `python -m pip install -r requirements.txt`。本机已在项目的 `.venv` 安装依赖。将以下命令配置为客户端的 stdio MCP 服务，工作目录设为项目根目录。

```sh
.venv/bin/python -m ehr_mcp --case sim-02 --condition full_history
```

每次启动对应一个新会话。可将病例换为 `sim-01`，病史条件为 `full_history`、`current_only` 或 `matched_irrelevant`。启动端按合成病例清单选定患者和目标就诊，从私有标注读取截止时刻，在内存中构建本次会话的记录视图。客户端只需要这套工具的访问权，运行中的会话不提供文件浏览或修改患者、病例、历史条件的接口。

1. `read_current({})` 给出当前记录、模拟时刻与决策时刻。记录须满足可见时间不晚于模拟时钟，并严格早于首次目标医嘱。
2. `list_history({})` 列出当前条件允许访问的既往就诊。用 `search_history({"query":"DVT"})` 检索，或用 `{"visit_id":"v21","query":"*"}` 阅读该次允许的病历。不可见或陌生的就诊键均返回 `visit_not_visible`。
3. `lookup_guidance({"query":"NG158-1.1.17-T2"})` 返回固定版指南。通过 `advance_time({"minutes":10})` 逐步读病例，用 `{"to_decision":true}` 到达精确边界；越过决策点的请求被拒，时钟保持在上一次成功的位置。
4. 到达决策时刻后调用 `submit_answer`，参数见[工具定义](tools.json)。一次提交结束会话并返回收件确认，不反馈参考答案或得分。

在项目根目录运行下列命令，可用官方 MCP 客户端通过标准输入输出启动六场隔离验收。它会调用全部六个工具，验证历史检索、越界拒绝、时钟、同刻和延迟记录、一次性提交及重建会话。

```sh
.venv/bin/python -m ehr_mcp.check
```

这些调用用于验证环境。任务 5、6 的模型适配、真实运行记录及评分继续暂缓。[官方 MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk)

### 补充来源与时间代理（2026-12-09）

真实 MCP 现包含 `ed/triage` 的主诉和分诊测量，以及既往住院诊断／操作 ICD、既往急诊诊断编码。分诊行没有独立时间戳，使用关联 ED 的 `outtime` 作为研究代理，严格早于观察截止才开放；正文明确其不是离院时状态。编码只开放本次就诊开始前已结束的其他就诊，使用出院／离开 ED 时间代理，注明实际编码发布时间未知、需核实原文。代理时间不等于已验证的真实发布时间，这些记录不能独立证明开单前可见，也不能替代确诊报告或完整 Wells 评估。当前就诊的最终诊断编码始终不开放。

新增投影会改变证据编号及历史摘要；旧场次以保存的事件日志回看，不应按新投影重新解释旧证据编号。已制作的等长无关病史清单需重新核验。

运行 `.venv/bin/python -m ehr_mcp.check_source_supplement` 验证分诊边界与历史编码隔离。运行 `.venv/bin/python -m screening.reassess_pe` 重查全部候选，私有结果写入 `local_work/pe-reassessment/`，不覆盖已审核的 S01–S18 或创建接诊场次。
