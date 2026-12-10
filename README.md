# ECE449 · Long-Horizon EHR Benchmark

本项目使用真实纵向 EHR，研究既往深静脉血栓或肺栓塞证据对疑似 PE 下一项检查的影响。像素医院工作台支持从授权源数据构建轨迹、连接本机 agent 进行 MCP 评测，以及保存和回看评测结果。项目用于回顾性研究与教学。

[Checkpoint Report（Word）](checkpoint-report.docx) · [Checkpoint Report（PDF）](checkpoint-report.pdf)

## S09 像素医院回放

[![S09 像素医院回放预览](replay/media/s09-pixel-hospital.png)](replay/media/s09-pixel-hospital.mp4)

[观看 S09 像素医院回放（MP4）](replay/media/s09-pixel-hospital.mp4)

视频包含 7 次封存工具调用，最后回到决策台。录屏隐藏了病历原文和证据编号。

## 启动工作台

在 macOS、Linux 或 Windows 的 WSL 中使用 Python 3.11 及以上。在仓库根目录执行：

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m replay.live
```

打开[像素医院](http://127.0.0.1:8765/)。使用 Windows 浏览器在 WSL 服务上创建会话时，页面生成可从 Windows 调用的 `wsl.exe` 配置。

## 准备授权病例和轨迹

把各患者 ZIP 放入 `reviewer_03/patient_packages/`，将分配及文件哈希清单放到 `reviewer_03/assigned_patients.csv`。有同批原有筛查及探索病例绑定文件时，保留原病例别名和目标就诊。需要从原包重新生成派生文件时运行：

```sh
.venv/bin/python screening/screen_candidates.py
.venv/bin/python screening/check_independent.py
.venv/bin/python -m screening.reassess_pe
.venv/bin/python -m screening.prepare_exploration
.venv/bin/python -m trajectory ingest
.venv/bin/python -m replay.build_real
```

筛查生成 `local_work/screening/{screening.json,sample.csv,independent_review.csv}`，候选复核和探索绑定分别写入 `local_work/pe-reassessment/` 和 `local_work/exploration/`。`trajectory ingest` 建立 `local_work/trajectory/records.sqlite3`，供来源查询和阶段基线统计使用。`replay.build_real` 生成 `local_work/real-replay/cases.js`，供首页列出可评测轨迹。更新数据产物后刷新首页。

要单独导出并检查纵向轨迹，可以指定已绑定病例并写入独立目录：

```sh
.venv/bin/python -m trajectory build --case S11 --output local_work/trajectory-rebuild
.venv/bin/python -m trajectory check --case S11 --output local_work/trajectory-rebuild
```

导出包括 `trajectory.json`、`events.jsonl.gz` 和授权复核用的 `sources.jsonl.gz`。患者包、条件核验材料、逐例来源和运行产物均保存在授权本机，由 Git 忽略。

## 创建 MCP 评测

1. 在首页选择评测轨迹并创建会话。将页面给出的 `command` 和 `args` 复制到本机 agent 的 stdio MCP 配置，并加载[像素医院接诊 Skill](replay/pixel-hospital/SKILL.md)。
2. Agent 连接后，通过 `read_current`、`list_history`、`search_history` 和 `read_record` 查证，通过 `lookup_guidance` 取固定版指南。查询列表可传 `next_offset` 分页，用 `evidence_id` 读取已开放的原文。`advance_time({"to_boundary":true})` 将模拟时钟推进到观察窗末。
3. Agent 用 `submit_answer` 提交后，工作台最后一步回到决策台。最终检查选择或 Wells 评分缺少记录时显示「未确定」。点击「保存到回放」将本场写入 `local_work/live/runs.sqlite3`，之后可从「已保存的评测」选择回看。点击「不保存」会清除本场临时记录。

首页默认使用完整病史和严格时间规则，只有事件时刻及最早可用时刻均已到达模拟时钟、可用时刻又严格早于观察窗末的记录才开放。首单尚未核验的病例以可定位的筛查检查作为研究代理边界，并在 MCP 返回中标记 `screening_proxy`。研究对照可用 `ehr_mcp.history_control` 为同一患者准备、核验等长无关病史清单。

## 恢复 checkpoint-real-01

在具备数据访问权限的机器上恢复同一次封存的文件：

```text
local_work/checkpoint/
├── annotation/checkpoint-real-01/
│   ├── manifest.json
│   ├── calls.jsonl
│   ├── output.json
│   ├── receipt.json
│   └── delivery-manifest.json
├── decisions.json
├── reviews/final-audit.json
└── trajectories/
    ├── S11/trajectory.json
    ├── S09/trajectory.json
    ├── S10/trajectory.json
    └── PE-R036/trajectory.json
```

从首页「封存回放」选择一条轨迹。`S11` 按归档的 15 次就诊播放。`S09`、`S10` 和 `PE-R036` 各自回看 7、9 和 7 次工具调用。四条轨迹各有独立的像素医院播放器和就诊明细，播放结束时回到决策台。回放 API 校验文件字节与 `final-audit.json`，原封存归档携带真实 23 次调用及 3 个决策分析节点。

取得同批原始病例包和原运行代码后，可以复验来源和原工具返回：

```sh
.venv/bin/python -m checkpoint.review --run checkpoint-real-01 --verify local_work/checkpoint/decisions.json --replay
```

如需创建新的 CLI 标注归档，用 `annotation start`、`annotation call` 和 `annotation finish` 记录实际执行，用 `checkpoint.review` 核查节点，再运行 `checkpoint.baseline` 和 `checkpoint.report` 生成同次交付清单。新归档使用新的运行标识。

## 代码入口

- `screening/` 和 `trajectory/` 负责真实病例筛查、来源核验及轨迹构建。
- `ehr_mcp/` 和 `guidance/` 负责时间投影、工具检索、作答与持久化。
- `replay/` 负责像素医院、评测会话和封存回看。
- `annotation/` 和 `checkpoint/` 负责标注运行、来源校验及封存产物。
