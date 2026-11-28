# 本地模拟 EHR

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
