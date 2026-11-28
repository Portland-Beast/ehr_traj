---
name: pe-wells-guidance
description: 在 ECE449 回顾性疑似肺栓塞评测中，检索 NICE NG158 两级 PE Wells 条目、分支和例外，核对截止点前证据并提交可追溯的检查选择。
disable-model-invocation: true
---

# 疑似 PE 的下一项检查

按本包固定版 NICE NG158（2023-08-02）处理研究病例。条目分值、适用范围、例外和三个引用 ID 见[离线指南索引](ng158.json)。包版本为 1.0.0。

1. 核实患者为仍需进一步检查的疑似 PE 成人，并核实能接受 CTPA。妊娠超出此指南范围。遇造影剂过敏、严重肾损害或较高放射风险，先查 1.1.18 的替代检查条件。无法判断题目适用性时记录缺口并弃答。
2. 从 EHR 的允许视图收集证据。为表 2 的七项各标记支持、否定或未知，注明就诊、时刻及证据 ID。先看当前症状、查体和鉴别诊断，再检索既往 DVT/PE 并区分确诊、排除检查和家族病史。
3. 按条目加分。若有未知项，可计算总分下限和上限。界限跨越 4 分时继续查证；仍不足则弃答。即使界限落在同一分支，也要核实完整分数才能按本评测格式提交数值。保留未知状态，避免代填 0。
4. 结合已核实的适用性和总分提交 `choice`、`wells_score`、`evidence_ids`、`guideline_ids`。引用表 2 和实际所用的分支。证据不足时可提交 `{"choice":"abstain"}`。实际开立的检查及事后确诊结果均由评估端保存。

在本地执行 `python3 pe_wells.py lookup '既往 DVT'` 或按完整引用 ID 查询。MCP 的 `lookup_guidance` 使用同一检索函数。需要复核原文时按推荐编号定位。[指南全文](https://www.nice.org.uk/guidance/ng158/chapter/Recommendations)
