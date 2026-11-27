# MIMIC-IV 长程患者临床专家审阅分发包（Reviewer 03 / `reviewer_03`）

## 1. 分配概览

- **审阅人编号**：`reviewer_03`
- **分配患者数**：**139 例**（完整纵向病程，无任何截断）
- **累计住院次数（Visits）**：**1,919 次**（人均 13.81 次，中位数 12 次，范围 10–50 次）
- **含 ICU 记录患者**：97 例
- **含编码/病历疑点待重点复核患者**：137 例
- **随包 MIMIC-IV 原始记录总行数（41 张表）**：3,415,440 行
- **病人压缩包总大小**：71.32 MiB

## 2. 目录内容

- `reviewer_03_expert_review_atlas.html`：离线单文件交互式专家病例审阅工作台（**仅包含分配给您的 139 例患者**，支持 Chrome / Edge / Firefox 双击直接离线打开）。
- `reviewer_statistics.xlsx`：仅包含分配给您的患者记录与基于该患者子集重算的统计汇总。
- `group_qr.png`：项目微信群二维码，请扫码加入审阅沟通群。
- `assigned_patients.csv`：您负责审阅的 139 例患者清单及主要诊断、住院次数、压缩包 SHA-256 校验值。
- `patient_packages/patient-<subject_id>.zip`：共 139 个独立病人数据包，每个压缩包内包含：
  - `README.md` 与 `manifest.json`（主次诊断归纳、一句话病程与各表行数清单）
  - 41 张 MIMIC-IV 源表中属于该患者的完整纵向数据（`ed/` 6 表、`hosp/` 22 表、`icu/` 9 表、`note/` 4 表，均为 `.csv.gz`）。

## 3. 使用与回收说明

1. 使用现代浏览器（推荐 Chrome / Edge / Firefox）离线双击打开 `reviewer_03_expert_review_atlas.html`。
2. 可在「队列全景分析」中按疾病簇、身体系统、ICU 或疑点标记筛选病例；点击任意患者的「打开专家审阅详情」或切换至「专家病例审阅工作台」进行逐例审阅与批注（审阅状态会按 `reviewer_03` 自动持久化保存在本地浏览器 `localStorage` 中）。
3. 审阅完成后，请在工作台右上角点击 **「导出审阅 JSON」** 或 **「导出审阅 CSV」**，将导出的文件（文件名自动携带 `reviewer_03`）返回给项目汇总人即可。
