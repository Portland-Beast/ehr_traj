/* The renderer accepts only the local, source-backed screening export. */
(() => {
  "use strict";
  const stations = {bed:"本次检查", records:"病史档案台", desk:"筛查复核台"};
  const activities = {
    intake:    {station:"bed",     icon:"file", caption:"翻看就诊登记"},
    reread:    {station:"bed",     icon:"file", caption:"核对生命体征"},
    list:      {station:"records", icon:"archive", caption:"逐项查找医嘱"},
    review:    {station:"records", icon:"book", caption:"翻查档案"},
    search:    {station:"records", icon:"search", caption:"检索既往病史"},
    decision:  {station:"desk",    icon:"file", caption:"对照筛查意见"}
  };
  const forms = {
    lab: {observation:{icon:"tube",caption:"翻看样本记录"}, report:{icon:"ledger",caption:"读取化验结果栏"}},
    imaging: {observation:{icon:"scanner",caption:"翻看影像目录"}, report:{icon:"file",caption:"定位报告中的检查目的"}}
  };
  const appearance = event => forms[event.medium]?.[event.recordStage] || activities[event.activity];
  const pathwayLabels = {
    "D-dimer":"D-dimer",
    "疑似直接 CTPA":"疑似直接 CTPA",
    "胸部 CTA 排假阳性":"主动脉 CTA 对照"
  };
  function validate(pack) {
    const text = value => typeof value === "string" && value.trim().length > 0;
    if (pack?.version !== 1 || !Array.isArray(pack.cases) || !pack.cases.length) return false;
    const ids = new Set();
    for (const item of pack.cases) {
      if (!item || !/^S\d{2}$/.test(item.id) || ids.has(item.id) || !Object.hasOwn(pathwayLabels,item.pathway) ||
          !text(item.disposition) || !Array.isArray(item.events) || !item.events.length) return false;
      ids.add(item.id);
      let reachedReview = false;
      for (const event of item.events) {
        if (!event || !Object.hasOwn(activities,event.activity) || activities[event.activity].station !== event.station ||
            !["record","review"].includes(event.kind) || (event.time !== null && !text(event.time)) ||
            ![event.shortLabel,event.title,event.intent,event.finding,event.evidenceLabel,event.timeLabel].every(text) ||
            !Array.isArray(event.sources) || !event.sources.every(row => row && /^E\d{2,}$/.test(row.id) && [row.source,row.text].every(text))) return false;
        if ((event.medium !== undefined || event.recordStage !== undefined) &&
            (event.kind !== "record" || !["lab","imaging"].includes(event.medium) ||
            !["observation","report"].includes(event.recordStage))) return false;
        if (event.kind === "review" && event.time !== null) return false;
        if (event.kind === "review") reachedReview = true;
        if (reachedReview && event.kind === "record") return false;
      }
    }
    return true;
  }
  window.realReplayUI = {stations, appearance, pathwayLabels, validate};
})();
