---
name: pixel-hospital
description: 通过像素医院为指定真实 MIMIC 就诊提供的 MCP，在回顾性疑似肺栓塞研究中查证可见病历、检索固定版指南，并提交检查选择或证据不足的结论。
---

# 像素医院 · 真实就诊

连接本场分配的 `pixel-hospital` stdio MCP。在账户有权处理这批研究数据的本机环境中操作。会话限定一次就诊及一种病史可见范围。通过 MCP 访问本场资料，查询顺序由你决定。

`read_current` 返回当前就诊记录、模拟时钟和观察窗口边界。初次进入时，时钟位于就诊起点。要调查**截止前全部已发布资料**，可调用 `advance_time({"to_boundary":true})`。`boundary_basis=screening_proxy` 表示采用首次可定位筛查检查作为研究代理边界，实际首次目标医嘱时刻未知。

用 `read_current` 查当次记录，用 `list_history` 和 `search_history` 查本场开放的既往资料。`unassigned` 表示已关联到患者、具体就诊归属不明。查询词 `*` 可遍历全部记录，亦可指定关键词、`category`、原表名 `source` 和相对事件时间范围。例如 `read_current({"source":"hosp/labevents","limit":50})` 查当次检验，`search_history({"query":"DVT","source":"note/radiology"})` 搜索既往影像报告全文。

列表返回预览、证据编号和下一页的 `next_offset`。用 `read_record({"evidence_id":"<返回的证据编号>"})` 打开测量值、单位或去标识文书原文。长文书将 `next_offset` 作为下次的 `offset` 继续读。影像报告如返回 `addendum_evidence_ids`，可按编号查阅已发布的补记。判断诊断时阅读所见、结论及上下文，区分确诊、排除、待排和仅在检查指征中提及。空结果只说明当前可见资料中没有检得。

用 `lookup_guidance` 获取本研究固定版 NICE NG158 的条目和引用 ID。必要时查阅随包提供的[离线指南索引](ng158.json)。只根据能确认在决策前可见的证据解释各项 Wells 条件。无法判断的条目保留为未知。

通过 `submit_answer` 提交有证据支持的选择，引用本场实际查到的记录和指南。信息不足时可用 `{"choice":"abstain"}`，可在 `reason` 中说明最关键的缺口。收到 `received: true` 表示提交已保存，本场结束。
