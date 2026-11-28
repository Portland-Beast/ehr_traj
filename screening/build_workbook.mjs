import fs from "node:fs/promises";
import path from "node:path";
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";

// An explicit module directory also supports the desktop's bundled runtime.
const moduleDir = process.env.CHECKPOINT_NODE_MODULES;
const { Workbook, SpreadsheetFile } = moduleDir
  ? await import(pathToFileURL(createRequire(path.join(path.resolve(moduleDir),"../package.json")).resolve("@oai/artifact-tool")).href)
  : await import("@oai/artifact-tool");

const [workDir, destination, previewDir] = process.argv.slice(2);
if (!workDir || !destination) throw new Error("Usage: build_workbook.mjs <local screening dir> <new xlsx> [preview dir]");
try {
  await fs.access(destination);
  throw new Error("Output exists. Choose another path to preserve any human review entries.");
} catch (err) {
  if (err.code !== "ENOENT") throw err;
}
const data = JSON.parse(await fs.readFile(path.join(workDir, "screening.json"), "utf8"));
const records = data.records;
const independentPath = path.join(workDir, "independent_review.csv");
const reviewed = new Map();
try {
  const reviewBook = await Workbook.fromCSV(await fs.readFile(independentPath, "utf8"), {sheetName: "Review"});
  const [keys, ...rows] = reviewBook.worksheets.getItemAt(0).getUsedRange().values;
  for (const row of rows) {
    const entry = Object.fromEntries(keys.map((k, i) => [k, row[i]]));
    if (entry.candidate_id) reviewed.set(entry.candidate_id, entry);
  }
} catch (err) {
  if (err.code !== "ENOENT") throw err;
}
const audited = reviewed.size === records.length && records.every(r => reviewed.has(r.candidate_id));
if (!audited && !previewDir) throw new Error("An independent review for every candidate is required for the final workbook.");

const wb = Workbook.create();
const summary = wb.worksheets.add("筛查汇总");
const cases = wb.worksheets.add("逐例筛查");
const evidence = wb.worksheets.add("证据索引");
const audit = wb.worksheets.add("独立审核");
const human = wb.worksheets.add("人工复核");
const sheets = [summary, cases, evidence, audit, human];
for (const sh of sheets) sh.showGridLines = false;
const navy = "#263C55";
const muted = "#526273";
const baseFont = {name: "Arial", size: 10, color: "#192F42"};
summary.tabColor = navy;
function block(sh, row, col, values) {
  sh.getRangeByIndexes(row-1, col-1, values.length, values[0].length).values = values;
}
function colWidths(sh, widths, rowCount) {
  widths.forEach((w, i) => { sh.getRangeByIndexes(0,i,rowCount,1).format.columnWidth = w; });
}
function header(range) {
  range.format.fill = navy;
  range.format.font = {...baseFont, color:"#FFFFFF", bold:true};
  range.format.horizontalAlignment = "center";
  range.format.verticalAlignment = "center";
  range.format.rowHeight = 24;
}
function grid(sh, headings, rows, widths, heights) {
  const count = rows.length+1;
  const area = sh.getRangeByIndexes(0,0,count,headings.length);
  block(sh,1,1,[headings,...rows]);
  area.format.font = baseFont;
  area.format.verticalAlignment = "center";
  area.format.wrapText = true;
  colWidths(sh, widths, count);
  header(sh.getRangeByIndexes(0,0,1,headings.length));
  rows.forEach((row,i) => {
    const band = sh.getRangeByIndexes(i+1,0,1,headings.length);
    band.format.rowHeight = heights(row);
    if (i%2 === 1) band.format.fill = "#F1F5F8";
  });
  sh.freezePanes.freezeRows(1);
  return area;
}
// Dates in these source tables are shifted local EHR times without a known zone.
// Treat them as Excel wall-clock values without converting to the host timezone.
function dateValue(s) {
  if (!s) return null;
  const epoch = Date.parse(s.trim().replace(" ","T")+"Z");
  if (!Number.isFinite(epoch)) throw new Error("Invalid source timestamp");
  return epoch/86400000 + 25569;
}
const cap = v => typeof v === "string" && v.startsWith("=") ? "'"+v : v;
const caseRows = records.map(r => [
  r.candidate_id, r.entry, r.decision, r.intent, r.reason, r.question, r.order,
  r.history, r.eligibility, r.wells, r.patient_key, r.visit_key, r.linkage,
  r.anchor_ref, r.anchor_type, dateValue(r.anchor), dateValue(r.cutoff), r.order_count
]);
grid(cases, ["候选","抽样入口","技术筛查结论","检查意图与依据","排除或暂缓原因","优先人工复核","首次医嘱","既往 DVT/PE","CTPA 适用性","开单前 Wells","患者键","就诊键","归属依据","观察事件定位","观察时间含义","观察时间","已核实首单时间","同类 POE 条数"],
  caseRows, [9,21,15,37,40,53,32,23,32,30,15,15,28,37,20,24,24,17], () => 50);
cases.getRange("P2:Q"+(records.length+1)).setNumberFormat("yyyy-mm-dd hh:mm:ss");
const evidenceRows = records.flatMap(r => r.evidence.map(e =>
  [r.candidate_id,e.topic,e.state,e.ref,dateValue(e.clock),cap(e.detail)]));
grid(evidence,["候选","证据项","证据用途与不确定性","来源表及记录定位","来源记录时间","记录摘录或筛查说明"],
  evidenceRows,[9,23,38,51,24,95],row => Math.max(44,22+Math.ceil(String(row[5]).length/75)*15));
evidence.getRange("E2:E"+(evidenceRows.length+1)).setNumberFormat("yyyy-mm-dd hh:mm:ss");
const auditRows = records.map(r => {
  const a = reviewed.get(r.candidate_id) || {};
  if (audited && (a.independent_group !== r.entry || a.independent_disposition !== r.decision)) {
    throw new Error("Unresolved difference in independent review for "+r.candidate_id);
  }
  return [r.candidate_id, a.independent_group ?? null, a.independent_disposition ?? null,
    a.source_ref ?? null, cap(a.rationale ?? null), cap(a.manual_query ?? null),
    audited ? r.decision+"。两轮技术核对一致。"+r.question : "独立审核进行中"];
});
grid(audit,["候选","独立入口判断","独立处置","复核来源定位","独立判断依据","建议人工核对","技术复核后的处理"],
  auditRows,[9,26,23,54,76,59,55], row => Math.max(56,22+Math.ceil(Math.max(String(row[4]).length/55,String(row[3]).length/39,String(row[5]).length/45,String(row[6]).length/38))*16));
const humanRows = records.flatMap(r => ["独立 A", "独立 B", "共识"].map(round=>
  [r.candidate_id,round,null,null,null,null,null,null,null,null,null,null,null,null]));
grid(human,["候选","复核轮次","审阅人","PE 开单意图及出处","CTPA 适用条件／例外","首次相关医嘱时间","目标医嘱定位","七项 Wells 依据与分值","既往 DVT/PE 及来源","指南适用性","处置","排除原因","未决问题或双方分歧","解决依据"],
  humanRows,[9,14,17,40,40,24,38,58,44,31,15,42,46,45],()=>34);
human.getRange("C2:N"+(humanRows.length+1)).format.fill = "#FFF7E4";
human.getRange("F2:F"+(humanRows.length+1)).setNumberFormat("yyyy-mm-dd hh:mm:ss");
human.getRange("K2:K"+(humanRows.length+1)).dataValidation = {rule:{type:"list", values:["纳入","排除","证据不足"]}};

colWidths(summary,[24,16,15,18,18],24);
summary.getRange("A1:E24").format.font = baseFont;
summary.getRange("A2").values = [["疑似肺栓塞候选就诊筛查"]];
summary.getRange("A2").format.font = {...baseFont,size:16,bold:true,color:navy};
summary.getRange("A2:E2").format.rowHeight = 30;
summary.getRange("A2:E2").format.borders = {bottom:{style:"thin",color:"#A9BACA"}};
summary.getRange("A4").values = [["Reviewer 03 · MIMIC-IV v3.1 · 每例对应一个患者的一次就诊"]];
summary.getRange("A4").format.font = {...baseFont,italic:true,color:muted};
block(summary,6,1,[["抽样入口","已筛就诊","纳入","排除","证据不足"]]);
header(summary.getRange("A6:E6"));
const groups = ["D-dimer","疑似直接 CTPA","胸部 CTA 排假阳性"];
block(summary,7,1,[...groups, "合计"].map(s=>[s]));
const bottom = records.length+1;
for (let row=7;row<=9;row++) {
  summary.getRange("B"+row).formulas = [['=COUNTIF(\'逐例筛查\'!$B$2:$B$'+bottom+',$A'+row+')']];
  for (const col of ["C","D","E"]) {
    summary.getRange(col+row).formulas = [['=COUNTIFS(\'逐例筛查\'!$B$2:$B$'+bottom+',$A'+row+',\'逐例筛查\'!$C$2:$C$'+bottom+','+col+'$6)']];
  }
}
for (const col of ["B","C","D","E"]) summary.getRange(col+"10").formulas = [["=SUM("+col+"7:"+col+"9)"]];
summary.getRange("A7:E10").format.rowHeight = 23;
summary.getRange("A10:E10").format.fill = "#DDE9EF";
summary.getRange("A10:E10").format.font = {...baseFont,bold:true};
const lines = [
  "阅读与复核",
  "观察时间取自化验采样或影像记录。只有已核实的目标医嘱时间才能用作 Wells 截止点。",
  "胸部 CTA 排假阳性单列计算。疑似直接 CTPA 仍须排查更早的 ED、外院或未关联 D-dimer。",
  "逐例筛查给出抽样依据和人工追问，证据索引保留源记录定位及时间含义。",
  "独立审核保留第二个 agent 的意见。人工复核页供两位审阅人独立填写并形成共识。",
  "上表按每次就诊的技术筛查结论计数。病例正式纳入以人工共识和可追溯医嘱为准。"
];
block(summary,13,1,lines.map(v=>[v]));
summary.getRange("A13").format.font = {...baseFont,bold:true,color:navy};
summary.getRange("A13:E18").format.rowHeight = 22;
wb.recalculate();
const totals=summary.getRange("B10:E10").values[0];
const expected=[records.length,...["纳入","排除","证据不足"].map(s=>records.filter(r=>r.decision===s).length)];
if (totals.some((v,i)=>v!==expected[i])) throw new Error("Summary values failed reconciliation: "+JSON.stringify(totals));
if (previewDir) {
  await fs.mkdir(previewDir,{recursive:true});
  const previews = [[summary,"A1:E18"],[cases,"A1:F5"],[evidence,"A1:F5"],[audit,"A1:G3"],[human,"A1:H4"]];
  for (const [sheet,range] of previews) {
    const image = await wb.render({sheetName:sheet.name,range,scale:0.9,format:"png"});
    await fs.writeFile(path.join(previewDir,sheet.name+".png"),new Uint8Array(await image.arrayBuffer()));
  }
}
await fs.mkdir(path.dirname(destination),{recursive:true});
await (await SpreadsheetFile.exportXlsx(wb)).save(destination);
console.log(JSON.stringify({encounters:records.length,evidence_rows:evidenceRows.length,independent_reviews:reviewed.size,totals}));
