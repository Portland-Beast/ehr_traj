/* A run's journal is the source of both the live room and its replay. */
(() => {
  "use strict";
  const get = id => document.getElementById(id);
  const tools = {
    read_anchor: ["回顾筛查检查（仅标注）", "records", "review", "file"],
    read_current: ["查阅本次就诊", "bed", "intake", "file"],
    list_history: ["打开既往就诊目录", "records", "list", "archive"],
    search_history: ["检索病史", "records", "search", "search"],
    read_record: ["翻阅记录原文", "records", "review", "book"],
    lookup_guidance: ["查阅临床指南", "desk", "guide", "book"],
    advance_time: ["推进临床时间", "bed", "wait", "clock"],
    submit_answer: ["提交接诊决定", "desk", "submit", "file"]
  };
  const states = {waiting:"等待模型连接", connected:"模型已连接", completed:"已提交 · 可回看", interrupted:"已断开 · 未提交"};
  const conditions = {full_history:"完整病史", current_only:"仅本次就诊", matched_irrelevant:"等长无关病史"};
  const categories = {measurement:"测量和检验", note:"临床记录", order:"医嘱", medication:"用药", procedure:"处置", encounter:"就诊动态"};
  const visitLabel = id => id === "unassigned" ? "患者级·就诊归属未定" : id === "current" ? "本次就诊" : id;
  const controlReasons = {
    no_prior_history:"该病例在观察窗内没有可供匹配的既往记录。",
    review_missing:"该病例缺少已审阅的对照记录。",
    review_invalid:"该病例的对照记录未通过校验。",
    unmatched:"已审阅记录未满足该病例的对照匹配条件。"
  };
  const decisions = {d_dimer_first:"先查 D-dimer", direct_ctpa:"直接 CTPA", abstain:"暂不作答"};
  const errors = {
    visit_not_visible:"该次既往就诊在当前病史范围内不可见。",
    record_not_visible:"在当前时刻和病史范围内无法读取这条记录。",
    after_observation_boundary:"请求的时间超过本次资料的观察窗。",
    evidence_not_retrieved:"引用的病例证据尚未经工具返回。",
    guidance_not_retrieved:"引用的指南条文尚未经工具返回。",
    empty_query:"检索内容为空。", invalid_arguments:"请求参数未通过校验。",
    unknown_tool:"服务端没有这个工具。", encounter_closed:"本次接诊已结束。",
    client_disconnected:"MCP 客户端已断开。", adapter_disconnected:"MCP 适配进程已断开。",
    run_completed:"会话已在该调用返回前完成。"
  };
  const phaseNames = {request:"收到请求", returned:"已返回", failed:"调用失败", connected:"已连接", ended:"已结束", interrupted:"已断开"};
  const phaseFor = event => ({call_started:"request", call_returned:"returned", call_failed:"failed", initialized:"connected"})[event.type] || event.type;
  const toolInfo = name => Object.hasOwn(tools, name) ? tools[name] : null;
  const titleFor = event => toolInfo(event.tool)?.[0] || event.tool || "调用工具";
  const lifecycleTitles = {connected:"模型接诊待命", ended:"接诊完成", interrupted:"会话中断"};
  const terminal = status => status === "completed" || status === "interrupted" || status === "annotation_archived";
  const wallTime = at => {
    const date = new Date(at);
    return Number.isNaN(date.valueOf()) ? "" : date.toLocaleTimeString("zh-CN", {hour12:false});
  };
  const runPath = run => "/api/runs/" + encodeURIComponent(run.id);
  const pageParams = new URLSearchParams(location.search);
  const liveMode = pageParams.get("live") === "1" && !pageParams.has("demo");
  let run = null, runs = [], events = [], pending = new Map(), requests = new Map();
  let selected = -1, following = false, playing = false, generation = 0;
  let lastShownAt = 0;
  let stream = null, retryTimer = null, frameTimer = null, creating = false;
  const local = ["127.0.0.1", "localhost", "[::1]"].includes(location.hostname) && ["http:", "https:"].includes(location.protocol);

  function node(tag, value, className) {
    const item = document.createElement(tag);
    if (value !== undefined && value !== null) item.textContent = String(value);
    if (className) item.className = className;
    return item;
  }
  const text = (id, value) => { get(id).textContent = value; };
  const json = value => JSON.stringify(value, null, 2);
  function notice(message = "") {
    text("notice", message);
    get("notice").hidden = !message;
  }
  async function api(url, init) {
    const response = await fetch(url, {cache:"no-store", ...init});
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new Error(typeof body.error === "string" ? body.error : "HTTP " + response.status);
    }
    return response.json();
  }
  function runLabel(item) {
    const date = new Date(item.created_at);
    const when = Number.isNaN(date.valueOf()) ? "" : date.toLocaleString("zh-CN", {month:"2-digit", day:"2-digit", hour:"2-digit", minute:"2-digit", hour12:false}) + " · ";
    return when + item.case_id + " · " + (conditions[item.condition] || item.condition) + " · " + (states[item.status] || item.status) + " · " + item.id.slice(0, 6);
  }
  function updateRunOptions() {
    const select = get("run-select");
    select.replaceChildren(new Option("选择会话", ""));
    for (const item of runs) select.add(new Option(runLabel(item), item.id));
    select.value = run?.id || "";
  }
  function savePosition() {
    if (!run || selected < 0) return;
    try {
      if (!following) sessionStorage.setItem("pixel-replay:" + run.id, String(events[selected].seq));
      else sessionStorage.removeItem("pixel-replay:" + run.id);
    } catch { /* The journal itself remains available when browser storage is disabled. */ }
  }
  function restoredIndex() {
    try {
      const seq = Number(sessionStorage.getItem("pixel-replay:" + run.id));
      return events.findIndex(event => event.seq === seq);
    } catch { return -1; }
  }
  function updateStatus(status, clientName) {
    if (!run) return;
    run.status = status;
    get("skill-link").hidden = false;
    if (clientName) run.client_name = clientName;
    const index = runs.findIndex(item => item.id === run.id);
    if (index < 0) runs.unshift(run);
    else runs[index] = run;
    updateRunOptions();
    text("run-state", states[status] || status);
    get("run-state").dataset.status = status;
    text("page-title", terminal(status) ? "接诊回看" : status === "waiting" ? "等待接入" : "接诊直播");
    document.title = get("page-title").textContent + " · 像素医院";
    get("lobby-intro").hidden = true;
    text("ward-context", [run.case_id, conditions[run.condition] || run.condition, run.client_name ? "客户端 " + run.client_name : ""].filter(Boolean).join(" · "));
    get("ward-context").hidden = false;
    window.setClinicianIdentity?.(run.client_name);
    if (status !== "waiting") {
      get("connection").open = false;
      get("connection").hidden = true;
    }
  }
  function connectionState(event) {
    if (phaseFor(event) === "connected") return "connected";
    if (event.type === "ended") return "completed";
    if (event.type === "interrupted") return "interrupted";
    return null;
  }
  function brief(value, limit = 50) {
    if (typeof value !== "string") return "";
    const chars = Array.from(value.trim().replace(/\s+/gu, " "));
    return chars.length > limit ? chars.slice(0, limit - 1).join("") + "…" : chars.join("");
  }
  function requestFor(event) {
    return event.type === "call_started" || event.source_type === "annotation_archive" ? event : requests.get(event.call_id);
  }
  function callLabel(event) {
    const start = requestFor(event);
    return start ? (start.source_type === "annotation_archive" ? "调用 #" : "请求 #") + start.seq : "";
  }
  function actionTitle(event, limit = 50) {
    const args = requestFor(event)?.arguments || {};
    const query = brief(args.query, limit);
    const visit = brief(visitLabel(args.visit_id), 14);
    const scope = visit ? visit + " 的病史" : "病史";
    switch (event.tool) {
      case "read_current":
        if (query && query !== "*") return "在本次就诊中查「" + query + "」";
        return categories[args.category] ? "查阅本次" + categories[args.category] : titleFor(event);
      case "read_record": {
        const id = brief(args.evidence_id, limit);
        return (args.offset > 0 ? "续读原文" : "翻阅原文") + (id ? " · " + id : "");
      }
      case "search_history":
        if (query === "*") return "翻阅" + (visit ? scope : "可见病史");
        return query ? "在" + scope + "中查「" + query + "」" : "检索" + scope;
      case "lookup_guidance":
        return query ? "在指南中查「" + query + "」" : "查阅临床指南";
      case "advance_time":
        if (args.to_boundary || args.to_decision) return "将时钟推进到观察窗末";
        return Number.isSafeInteger(args.minutes) ? "推进 " + args.minutes + " 分钟" : titleFor(event);
      case "submit_answer": {
        const choice = typeof args.choice === "string" && Object.hasOwn(decisions, args.choice) ? decisions[args.choice] : brief(args.choice, limit);
        return choice ? "提交决定 · " + choice : titleFor(event);
      }
      default:
        return toolInfo(event.tool) ? titleFor(event) : "调用工具「" + (brief(event.tool, limit) || "名称未记录") + "」";
    }
  }
  function phaseNote(event) {
    const phase = phaseFor(event);
    if (phase === "request") {
      if (event.tool === "submit_answer") return "等待提交回执";
      return "等待工具返回";
    }
    if (phase === "failed" || phase === "returned") return resultSummary(event);
    if (phase === "connected") return brief(event.client_name) || "MCP 客户端已就绪";
    if (phase === "interrupted") return "未记录成功提交";
    if (phase === "ended") return "可回看全部事件";
    return "";
  }
  function appendRow(event, index) {
    const phase = phaseFor(event);
    const button = node("button", null, "journal-row");
    button.type = "button";
    button.dataset.index = index;
    const copy = node("div", null, "journal-copy");
    copy.append(node("strong", (event.source_type === "annotation_archive" ? event.case_id + " · " : "") + (lifecycleTitles[phase] || actionTitle(event))));
    const detail = node("div", null, "journal-note");
    const pair = callLabel(event);
    if (pair) detail.append(node("span", pair, "call-pair"));
    const note = phaseNote(event);
    if (note) detail.append(node("span", note, "call-note"));
    copy.append(detail);
    button.append(node("span", "#" + event.seq), copy);
    const label = node("span", phaseNames[phase] || event.type, "phase");
    label.dataset.phase = phase;
    const time = node("time", wallTime(event.at));
    if (event.at) time.dateTime = event.at;
    button.append(label, time);
    const li = node("li");
    li.append(button);
    get("event-list").append(li);
  }
  function ingest(batch, liveUpdate) {
    for (const event of batch) {
      if (Number.isSafeInteger(event.seq) && event.seq > events.length) pending.set(event.seq, event);
    }
    let newestStatus, clientName;
    while (pending.has(events.length + 1)) {
      const event = pending.get(events.length + 1);
      pending.delete(event.seq);
      if ((event.type === "call_started" || event.source_type === "annotation_archive") && event.call_id) requests.set(event.call_id, event);
      appendRow(event, events.length);
      events.push(event);
      newestStatus = connectionState(event) || newestStatus;
      if (event.client_name) clientName = event.client_name;
    }
    if (newestStatus) updateStatus(newestStatus, clientName);
    get("journal-empty").hidden = !!events.length;
    text("journal-count", events.length + " 条事件");
    const end = events.at(-1);
    if (end?.type === "ended" || end?.type === "interrupted") {
      const start = events[0];
      const seconds = Math.max(0, Math.round((Date.parse(end.at) - Date.parse(start.at)) / 1000));
      const duration = seconds < 60 ? seconds + " 秒" : Math.floor(seconds / 60) + " 分 " + (seconds % 60) + " 秒";
      text("finish-title", end.type === "ended" ? "提交回执已保存" : "接诊中断，未提交");
      text("finish-summary", [requests.size + " 次工具调用", events.length + " 条事件",
        start.type === "connected" && Number.isFinite(seconds) ? "接入时长 " + duration : ""].filter(Boolean).join(" · "));
      get("run-finish").dataset.status = end.type;
      get("run-finish").hidden = false;
    }
    if (liveUpdate && following && events.length) {
      if (selected < 0) show(0);
      scheduleFrames();
    }
    controls();
  }
  function fact(parent, name, value) {
    if (value === undefined || value === null || value === "") return;
    const row = node("dl", null, "fact");
    row.append(node("dt", name), node("dd", typeof value === "object" ? json(value) : value));
    parent.append(row);
  }
  function raw(parent, title, value) {
    if (value === undefined) return;
    const details = node("details", null, "payload");
    details.append(node("summary", title));
    // Defer potentially long EHR JSON until the user opens the disclosure.
    details.addEventListener("toggle", () => {
      if (details.open && details.childElementCount === 1) details.append(node("pre", json(value), "event-json"));
    });
    parent.append(details);
  }
  function excerpt(parent, id, content, source) {
    const box = node("div", null, "evidence");
    box.append(node("small", id), node("p", content ?? ""));
    if (source) box.append(node("small", source));
    parent.append(box);
  }
  function resultSummary(event) {
    const result = event.result || {};
    if (event.type === "call_failed") {
      if (Object.hasOwn(errors, result.error)) return errors[result.error];
      return result.error ? "调用失败 · " + (brief(result.error, 80) || "请查看错误详情") : "服务端记录了调用失败。";
    }
    if (event.tool === "read_record" && result.record) {
      const offset = result.offset ?? requestFor(event)?.arguments?.offset ?? 0;
      const length = Array.from(result.record.text || "").length;
      if (!length) return "此页没有原文字符。";
      return "本页为第 " + (offset + 1) + "–" + (offset + length) + " 个字符，原文共 " + result.total_chars + " 个字符。";
    }
    if (Array.isArray(result.records)) {
      const count = result.records.length;
      if (event.tool === "search_history" && Number.isSafeInteger(result.total)) {
        if (result.total === 0) return "命中 0 条可见记录。";
        if (result.total === count) return "命中并返回 " + count + " 条记录。";
        return "共命中 " + result.total + " 条，本页返回 " + count + " 条。";
      }
      return "本次返回 " + count + " 条可见记录。" + (result.next_offset != null ? "还有后续分页。" : "");
    }
    if (Array.isArray(result.visit_ids)) {
      const visits = result.visit_ids.filter(id => id !== "unassigned");
      return "本次返回 " + visits.length + " 次可见的既往就诊" +
        (visits.length < result.visit_ids.length ? "，另有患者级记录（就诊归属未定）。" : "。");
    }
    if (Array.isArray(result.passages)) return "本次返回 " + result.passages.length + " 段指南条文。";
    if (event.tool === "advance_time") {
      const clock = brief(event.sim_time || result.sim_time);
      return (result.at_boundary === true ? "已到观察窗末" : "病例时间已更新") + (clock ? " · " + clock : "") + "。";
    }
    if (event.tool === "submit_answer") return result.received === true ? "回执已到，服务端已接收这个决定。" : "工具已返回，返回中未确认接收决定。";
    return "已收到该次工具调用的返回。";
  }
  function showRecordPage(event, parent) {
    const {record, next_offset:nextOffset} = event.result;
    const offset = event.result.offset ?? requestFor(event)?.arguments?.offset ?? 0;
    fact(parent, "所属就诊", visitLabel(record.visit_id));
    fact(parent, "记录类别", categories[record.category] || record.category);
    fact(parent, "发生时间", record.event_at);
    if (record.stored_at) fact(parent, "原始登记时间", record.stored_at);
    fact(parent, "可见时间", record.available_at);
    if (record.parent_evidence_id) fact(parent, "关联原报告", record.parent_evidence_id);
    if (record.addendum_evidence_ids?.length) fact(parent, "已可见补记", record.addendum_evidence_ids.join("、"));
    if (record.measurement) fact(parent, record.measurement, [record.value, record.unit].filter(Boolean).join(" "));
    excerpt(parent, record.evidence_id || "记录原文", record.text, record.source_locator);
    for (const [label, findPage] of [
      ["查看已读取的上一页", item => offset > 0 && item.result.next_offset === offset],
      ["查看已读取的下一页", item => nextOffset != null && (item.result.offset ?? requestFor(item)?.arguments?.offset ?? 0) === nextOffset]
    ]) {
      const page = events.findIndex(item => item.tool === "read_record" && item.type === "call_returned" &&
        item.result?.record?.evidence_id === record.evidence_id && (event.source_type !== "annotation_archive" || item.case_id === event.case_id) && findPage(item));
      if (page < 0) continue;
      const button = node("button", label, "quiet-button");
      button.type = "button";
      button.addEventListener("click", () => seek(page));
      parent.append(button);
    }
    if (nextOffset != null) fact(parent, "下一页字符偏移", nextOffset);
  }
  function filterFacts(parent, args) {
    if ("query" in args) fact(parent, "查询内容", args.query);
    if ("visit_id" in args) fact(parent, "查询范围", visitLabel(args.visit_id));
    if ("category" in args) fact(parent, "记录类别", categories[args.category] || args.category);
    if ("source" in args) fact(parent, "来源表", args.source);
    if ("from_time" in args) fact(parent, "发生时间从", args.from_time);
    if ("to_time" in args) fact(parent, "发生时间至", args.to_time);
  }
  function addResult(event, parent) {
    const result = event.result || {};
    const start = requests.get(event.call_id);
    fact(parent, "病例相对时间", event.sim_time || result.sim_time);
    if (event.source_type === "annotation_archive") {
      fact(parent, "所属病例", event.case_id);
      fact(parent, "计时说明", "原日志记录调用时刻；未记录独立返回时刻或耗时。");
    }
    if (event.type === "call_failed") {
      fact(parent, "错误代码", result.error);
    } else {
      if (result.observation_end) fact(parent, "观察窗末", result.observation_end);
      if (result.boundary_basis) {
        const bases = {verified_target_order:"已核实的首次目标医嘱", screening_proxy:"筛查代理边界，首次目标医嘱时刻未知"};
        fact(parent, "边界依据", bases[result.boundary_basis] || result.clock_basis || result.boundary_basis);
      }
      if (["read_current","search_history"].includes(event.tool) && start?.arguments) filterFacts(parent, start.arguments);
      if (event.tool === "read_record" && result.record) showRecordPage(event, parent);
      if (event.tool === "read_anchor") { fact(parent, "研究视图", "回顾性锚点，仅用于标注，不进入决策时输入"); excerpt(parent, "筛查检查原文", result.text, result.source_table); }
      if (Array.isArray(result.records)) for (const row of result.records.slice(0, 2)) {
        excerpt(parent, row.evidence_id || "返回记录", row.text, row.source_locator);
      }
      if (Array.isArray(result.passages)) for (const row of result.passages.slice(0, 2)) {
        excerpt(parent, row.id || "指南条文", row.text);
      }
      if (Array.isArray(result.visit_ids)) {
        fact(parent, "既往就诊", result.visit_ids.filter(id => id !== "unassigned").join("、"));
        if (result.visit_ids.includes("unassigned")) fact(parent, "其他病史范围", visitLabel("unassigned"));
      }
      if (event.tool === "submit_answer" && result.received && start) {
        const args = start.arguments || {};
        fact(parent, "模型选择", decisions[args.choice] || args.choice);
        fact(parent, "模型所报 Wells 分", args.wells_score);
        if (result.score_range) fact(parent, "Wells 分数范围", result.score_range.join(" – "));
        if (args.gap_reason) fact(parent, "缺口类别", args.gap_reason);
        fact(parent, "评分状态", "已收件，尚无核验参考答案");
        fact(parent, "模型给出的理由", args.reason);
        if (args.evidence_ids?.length) fact(parent, "引用证据", args.evidence_ids.join("、"));
        if (args.guideline_ids?.length) fact(parent, "引用指南", args.guideline_ids.join("、"));
      }
    }
    raw(parent, "查看完整返回", event.result);
    if (start) raw(parent, "查看对应请求", start.arguments);
  }
  function appearance(event, index) {
    const info = toolInfo(event.tool);
    if (!info) return event.type === "call_failed" ? {
      title:"工具调用失败", activity:"denied", station:"desk", icon:"stop", phase:"failed", outcome:"denied"
    } : null;
    const [title, station, normal, icon] = info;
    const phase = phaseFor(event);
    const args = (phase === "request" ? event : requests.get(event.call_id))?.arguments || {};
    const result = phase === "returned" ? event.result || {} : {};
    let activity = normal;
    if (normal === "intake" && events.slice(0, index).some(prior => prior.tool === event.tool && prior.type === "call_returned" && prior.call_id !== event.call_id)) activity = "reread";
    if (normal === "wait" && (args.to_boundary || args.to_decision)) activity = "decision";
    if (phase === "failed") activity = "denied";
    const empty = [result.records, result.visit_ids, result.passages].some(items => Array.isArray(items) && !items.length);
    const record = event.tool === "read_record" ? result.record : null;
    const source = record?.source_locator?.split(" ·", 1)[0];
    const medium = source === "note/radiology" ? "imaging" : ["hosp/labevents", "hosp/microbiologyevents"].includes(source) ? "lab" : null;
    const pageTitle = medium === "imaging" ? "读影像报告" : medium === "lab" ? "核对检验明细" : title;
    return {title:pageTitle, station: activity === "decision" || activity === "denied" ? "desk" : station, activity, icon, phase,
      medium, recordStage:medium ? "report" : null,
      outcome:phase === "request" ? "pending" : phase === "failed" ? "denied" : empty ? "empty" : "ok",
      simTime:event.sim_time || result.sim_time, advancedMinutes: phase === "returned" ? args.minutes : undefined};
  }
  function scene(view, presence, title, label, event) {
    const ward = get("ward");
    ward.dataset.location = view?.station || "";
    ward.dataset.activity = view?.activity || "";
    const isCall = event && ["call_started", "call_returned", "call_failed"].includes(event.type);
    get("scene-bubble").hidden = !view && !isCall;
    get("closeup-box").hidden = !view;
    for (const station of ward.querySelectorAll("[data-station]")) {
      if (station.dataset.station === view?.station) station.setAttribute("aria-current", "location");
      else station.removeAttribute("aria-current");
    }
    const note = isCall ? phaseNote(event) : label;
    get("room").setAttribute("aria-label", title + (note ? " · " + note : ""));
    if (view || isCall) {
      text("bubble-title", isCall ? actionTitle(event, 14) : title);
      text("bubble-phase", brief(note, 28));
      get("bubble-icon").dataset.icon = view?.icon || "signal";
      text("closeup-caption", isCall ? (view?.title || title) + " · " + label : title);
    }
    if (view) window.drawRoom(view);
    else window.drawPresence?.(presence);
  }
  function show(index) {
    selected = index;
    lastShownAt = performance.now();
    const event = events[index];
    const data = get("event-data");
    data.replaceChildren();
    const phase = event ? phaseFor(event) : "";
    const phaseLabel = phaseNames[phase] || "";
    text("event-phase", phaseLabel);
    get("event-phase").dataset.phase = phase;
    const meta = event ? ["事件 #" + event.seq, (event.source_type === "annotation_archive" ? "记录调用 " : "本机 ") + wallTime(event.at), event.case_id, event.tool, callLabel(event)].filter(Boolean).join(" · ") : run ? run.case_id + " · " + conditions[run.condition] : "诊室待命";
    text("event-meta", meta);
    let title, summary, view, presence = "waiting";
    if (!event) {
      title = run ? "等待模型连接" : liveMode ? "等待接诊" : "等待载入";
      summary = run ? "模型完成 MCP 初始化后，医生才会进入观察室。" : liveMode
        ? "创建会话，或打开已有会话查看记录。"
        : "载入封存运行后可查看工具调用。";
    } else if (phase === "connected") {
      title = lifecycleTitles[phase]; presence = "idle";
      summary = (event.client_name || "MCP 客户端") + " 已完成初始化，等待下一次工具请求。";
    } else if (phase === "interrupted") {
      title = "模型已断开"; summary = "会话中断，未记录成功提交。已发生的事件可以继续回看。";
      fact(data, "中断原因", Object.hasOwn(errors, event.reason) ? errors[event.reason] : event.reason);
    } else if (phase === "ended") {
      title = "接诊完成"; summary = "本次会话已结束，可以从第一条事件开始回看。";
      const receipt = events.slice(0, index).reverse().find(item => item.type === "call_returned" && item.tool === "submit_answer" && item.call_id === event.call_id && item.result?.received === true);
      if (receipt) {
        view = appearance(receipt, index);
        const args = requests.get(receipt.call_id)?.arguments || {};
        fact(data, "已接收的决定", decisions[args.choice] || args.choice);
        fact(data, "评分状态", "探索运行，未评分");
        if (args.reason) fact(data, "提交理由", args.reason);
      }
    } else {
      view = appearance(event, index);
      presence = "idle";
      title = actionTitle(event);
      if (phase === "request") {
        summary = event.tool === "submit_answer" ? "服务端收到提交请求，正在等待接收决定的回执。" : "服务端收到模型的调用请求，正在等待工具返回。";
        fact(data, "病例相对时间", event.sim_time);
        const args = event.arguments || {};
        filterFacts(data, args);
        if ("evidence_id" in args) fact(data, "打开证据", args.evidence_id);
        if ("offset" in args) fact(data, event.tool === "read_record" ? "起始字符偏移" : "起始记录偏移", args.offset);
        if ("limit" in args) fact(data, event.tool === "read_record" ? "最多返回字符" : "最多返回条数", args.limit);
        if ("minutes" in args) fact(data, "请求推进", args.minutes + " 分钟");
        if (args.to_boundary || args.to_decision) fact(data, "请求推进至", "本次资料的观察窗末");
        if ("choice" in args) fact(data, "请求提交", typeof args.choice === "string" && Object.hasOwn(decisions, args.choice) ? decisions[args.choice] : args.choice);
        raw(data, "查看请求参数", event.arguments);
      } else if (phase === "returned" || phase === "failed") {
        summary = resultSummary(event); addResult(event, data);
      } else {
        title = event.type; summary = "会话日志已记录此事件。";
      }
    }
    text("event-title", title); text("event-summary", summary);
    scene(view, presence, title, phaseLabel, event);
    const list = get("event-list");
    list.querySelector("[aria-current]")?.removeAttribute("aria-current");
    const active = list.children[index]?.firstElementChild;
    if (active) {
      active.setAttribute("aria-current", "step");
      const rect = active.getBoundingClientRect(), box = list.getBoundingClientRect();
      if (rect.bottom > box.bottom) list.scrollTop += rect.bottom - box.bottom;
      else if (rect.top < box.top) list.scrollTop += rect.top - box.top;
    }
    savePosition();
    controls();
  }
  function controls() {
    const total = events.length;
    const range = get("scrubber");
    range.disabled = total < 2;
    range.max = Math.max(0, total - 1); range.value = Math.max(0, selected);
    range.style.setProperty("--progress", (total > 1 ? 100 * selected / (total - 1) : 0) + "%");
    text("counter", (selected + 1) + " / " + total);
    text("view-mode", !total ? "事件进度" : playing ? "回看中" : following && !terminal(run?.status) ? "直播进度" : "回看进度");
    get("prev").disabled = selected <= 0;
    get("next").disabled = selected >= total - 1;
    get("play").disabled = total < 2;
    get("play").setAttribute("aria-pressed", String(playing));
    get("play").querySelector("i").dataset.icon = playing ? "pause" : "play";
    get("play").querySelector("span").textContent = playing ? "暂停回看" : "播放回看";
    const follow = get("follow");
    follow.disabled = !total || (selected === total - 1 && (following || terminal(run?.status)));
    follow.textContent = !terminal(run?.status) && following && selected >= total - 1 ? "正在直播" : "跳到最新";
  }
  function stopFrames() {
    clearTimeout(frameTimer); frameTimer = null;
    following = false; playing = false;
  }
  function scheduleFrames() {
    if (frameTimer !== null || (!following && !playing)) return;
    if (selected >= events.length - 1) {
      if (playing) { playing = false; controls(); }
      return;
    }
    const token = generation;
    // Give short calls a readable request frame. After an idle period, start
    // the next received event immediately. Catch up on bursts without skipping.
    const lag = events.length - 1 - selected;
    const dwell = following ? Math.max(360, 760 / Math.sqrt(lag)) : 1750;
    const delay = following ? Math.max(0, dwell - (performance.now() - lastShownAt)) : dwell;
    frameTimer = setTimeout(() => {
      frameTimer = null;
      if (generation !== token || (!following && !playing)) return;
      show(selected + 1);
      scheduleFrames();
    }, delay);
  }
  function seek(index) {
    stopFrames();
    if (events.length) show(Math.max(0, Math.min(index, events.length - 1)));
  }
  function clearWire() {
    if (stream) stream.close();
    stream = null;
    clearTimeout(retryTimer); retryTimer = null;
  }
  function retry(token) {
    if (generation !== token || retryTimer !== null) return;
    if (stream) stream.close();
    stream = null;
    notice("诊室正在重新连接本机事件流。已接收的记录仍可回看。");
    retryTimer = setTimeout(() => {
      retryTimer = null;
      if (generation === token) watch(token);
    }, 1500);
  }
  async function watch(token) {
    const path = runPath(run);
    try {
      const response = await api(path + "/events?after=" + events.length);
      if (generation !== token) return;
      ingest(response.events, true);
      notice();
      if (terminal(run.status)) return;
      const incoming = new EventSource(path + "/stream?after=" + events.length);
      stream = incoming;
      incoming.onmessage = message => {
        if (generation !== token || incoming !== stream) return;
        try {
          const event = JSON.parse(message.data);
          ingest([event], true);
          if (terminal(run.status)) clearWire();
          else if (pending.size) retry(token);
        } catch { retry(token); }
      };
      incoming.onerror = () => {
        if (generation === token && incoming === stream) retry(token);
      };
    } catch {
      if (generation === token) retry(token);
    }
  }
  function resetRoom() {
    generation++;
    window.dispatchEvent(new CustomEvent("pixel-mode", {detail:{mode:"clinical"}}));
    clearWire(); stopFrames();
    run = null; events = []; requests = new Map(); pending = new Map();
    get("event-list").replaceChildren();
    get("journal-empty").hidden = false;
    text("journal-empty", liveMode ? "连接模型后，工具请求和返回会依次出现在这里。" : "载入后可查看真实工具调用。");
    text("journal-count", "0 条事件"); text("run-state", liveMode ? "待接诊" : "待载入");
    delete get("run-state").dataset.status;
    get("ward-context").hidden = true; text("ward-context", "");
    get("connection").hidden = true; get("connection").open = false;
    window.setClinicianIdentity?.(null);
    get("run-finish").hidden = true;
    text("page-title", liveMode ? "接诊大厅" : "阶段演示");
    document.title = liveMode ? "像素医院 · 实时诊室" : "像素医院 · 阶段演示";
    text("lobby-intro", liveMode ? "选择一次真实就诊，或打开已经保存的接诊记录。" : "回看本次阶段展示的封存标注运行。");
    get("lobby-intro").hidden = false;
    text("config", ""); text("copy-state", "");
    get("run-select").value = "";
    show(-1);
  }
  async function openRun(id, supplied) {
    resetRoom(); notice();
    if (!id) return;
    const token = generation;
    const path = "/api/runs/" + encodeURIComponent(id);
    try {
      const detail = supplied || await api(path);
      if (generation !== token) return;
      const saved = await api(path + "/events?after=0");
      if (generation !== token) return;
      run = detail.run;
      updateStatus(run.status, run.client_name);
      const config = detail.config;
      if (config != null && run.status === "waiting") {
        text("config", typeof config === "string" ? config : json(config));
        get("connection").hidden = false;
        get("connection").open = run.status === "waiting";
      }
      ingest(saved.events, false);
      const restored = restoredIndex();
      following = restored < 0 && !terminal(run.status);
      const index = restored >= 0 ? restored : following ? events.length - 1 : events.length ? 0 : -1;
      show(index);
      if (!terminal(run.status)) watch(token);
    } catch (error) {
      if (generation === token) notice("无法打开会话 · " + error.message);
    }
  }
  function selectRun(id, supplied) {
    const url = new URL(location.href);
    url.searchParams.delete("demo");
    url.hash = id ? "run=" + encodeURIComponent(id) : "";
    history.replaceState(null, "", url);
    return openRun(id, supplied);
  }
  function idFromLocation() { return new URLSearchParams(location.hash.slice(1)).get("run") || ""; }
  function startup(message) {
    get("startup").hidden = false;
    text("startup-message", message);
  }
  function updateConditions(cases) {
    const item = cases.find(row => row.id === get("case-select").value);
    const condition = get("condition-select");
    const control = condition.querySelector('option[value="matched_irrelevant"]');
    control.disabled = !(item?.control_policies || []).includes(get("time-policy").value);
    if (control.disabled && condition.value === control.value) condition.value = "full_history";
    const hint = get("control-hint");
    hint.hidden = !item || !control.disabled;
    hint.hidden = !item;
    hint.textContent = item ? (item.exploratory ? "探索候选尚未完成核验，可能仍因证据不足而弃答。" + (item.original_case ? "该候选与原 " + item.original_case + " 是同一次就诊。" : "") : "") + (!control.disabled ? "" : "等长无关病史暂不可用。" + (controlReasons[item.control_status] || "此病例尚无可用的对照匹配。")) : "";
    hint.hidden = !hint.textContent;
  }
  async function setup() {
    resetRoom();
    if (!local) {
      startup("在有病例授权的电脑上，从项目根目录运行服务，然后打开本地诊室。");
      return;
    }
    if (!liveMode) return;
    const [catalog, history] = await Promise.allSettled([api("/api/cases"), api("/api/runs")]);
    if (catalog.status === "rejected" && history.status === "rejected") {
      startup("未能连接本机诊室服务。启动服务后，从下方链接进入。");
      return;
    }
    get("skill-link").hidden = run?.status === "annotation_archived"; get("lobby").hidden = false;
    const cases = catalog.status === "fulfilled" ? catalog.value.cases : [];
    const select = get("case-select");
    for (const [label, exploratory] of [["探索候选 · 尚未核验", true], ["原抽样就诊", false]]) {
      const group = document.createElement("optgroup"); group.label = label;
      for (const item of cases.filter(row => Boolean(row.exploratory) === exploratory)) {
        group.append(new Option(item.id + (item.original_case ? "（同 " + item.original_case + "）" : "") + (item.pathway ? " · " + item.pathway : ""), item.id));
      }
      if (group.children.length) select.append(group);
    }
    select.disabled = get("create-run").disabled = !cases.length;
    if (!cases.length) select.add(new Option("暂无可用真实就诊", ""));
    select.addEventListener("change", () => updateConditions(cases));
    get("time-policy").addEventListener("change", () => updateConditions(cases));
    updateConditions(cases);
    if (history.status === "fulfilled") runs = history.value.runs;
    updateRunOptions();
    if (run?.status === "annotation_archived") return;
    const id = idFromLocation();
    if (id) await openRun(id);
    if (catalog.status === "rejected") notice("无法读取本机病例目录 · " + catalog.reason.message);
    else if (!cases.length) notice("请先在这台获授权的电脑上准备真实病例，已有会话仍可回看。");
    if (history.status === "rejected") notice("无法读取会话列表 · " + history.reason.message);
  }
  get("run-select").addEventListener("change", event => selectRun(event.target.value));
  get("new-run").addEventListener("submit", async event => {
    event.preventDefault();
    if (creating || !get("case-select").value) return;
    creating = true;
    const token = generation;
    get("create-run").disabled = true; notice();
    try {
      const detail = await api("/api/runs", {method:"POST", headers:{"Content-Type":"application/json"},
        body:JSON.stringify({case_id:get("case-select").value, condition:get("condition-select").value, time_policy:get("time-policy").value})});
      if (generation === token) await selectRun(detail.run.id, detail);
      else if (!runs.some(item => item.id === detail.run.id)) { runs.unshift(detail.run); updateRunOptions(); }
    } catch (error) {
      if (generation === token) notice("创建会话失败 · " + error.message);
    } finally {
      creating = false; get("create-run").disabled = false;
    }
  });
  get("copy-config").addEventListener("click", async () => {
    const token = generation;
    try {
      await navigator.clipboard.writeText(get("config").textContent);
      if (token === generation) text("copy-state", "已复制");
    } catch {
      if (token !== generation) return;
      const range = document.createRange();
      range.selectNodeContents(get("config"));
      const selection = window.getSelection();
      selection.removeAllRanges(); selection.addRange(range);
      text("copy-state", "已选中，可使用系统复制键");
    }
  });
  get("event-list").addEventListener("click", event => {
    const row = event.target.closest("button[data-index]");
    if (row) seek(Number(row.dataset.index));
  });
  get("prev").addEventListener("click", () => seek(selected - 1));
  get("next").addEventListener("click", () => seek(selected + 1));
  get("scrubber").addEventListener("input", event => seek(Number(event.target.value)));
  get("replay-run").addEventListener("click", () => {
    if (!events.length || !terminal(run?.status)) return;
    stopFrames();
    window.drawPresence?.("waiting");
    playing = events.length > 1;
    show(0);
    scheduleFrames();
    get("ward").scrollIntoView({block:"start", behavior:"instant"});
  });
  get("play").addEventListener("click", () => {
    if (playing) { seek(selected); return; }
    stopFrames(); playing = true;
    if (selected === events.length - 1) show(0);
    controls(); scheduleFrames();
  });
  get("follow").addEventListener("click", () => {
    stopFrames(); following = !terminal(run?.status);
    if (events.length) show(events.length - 1);
  });
  for (const link of document.querySelectorAll('header a[href^="#"]')) {
    link.addEventListener("click", event => {
      event.preventDefault();
      document.querySelector(link.hash)?.scrollIntoView();
    });
  }
  window.addEventListener("hashchange", () => {
    if (local && liveMode && !new URLSearchParams(location.search).has("demo") && idFromLocation() !== (run?.id || "")) openRun(idFromLocation());
  });
  window.addEventListener("pagehide", () => { savePosition(); clearWire(); });
  window.addEventListener("pageshow", event => {
    if (event.persisted && run && !terminal(run.status)) watch(generation);
  });
  window.loadAnnotationDemo = payload => {
    resetRoom(); notice();
    run = {id:payload.run.id, case_id:"S09 / S10 / PE-R036", status:"annotation_archived", condition:"full_history", client_name:"标注 agent · 已封存"};
    text("page-title", "真实 agent 演示回看");
    document.title = "真实 agent 演示 · 像素医院";
    text("run-state", "已封存 · 标注工作流"); get("run-state").dataset.status="annotation_archived";
    get("lobby-intro").hidden=true;
    get("lobby").hidden=true;
    get("control-hint").hidden=true;
    text("ward-context", "真实 Codex 标注 agent · CLI工具 · 三个病例 · 回看已完成执行，非当前直播");
    get("ward-context").hidden=false;get("skill-link").hidden=true;
    window.setClinicianIdentity?.("标注 agent");
    ingest(payload.events,false);
    text("finish-title", "真实标注输出已封存");
    text("finish-summary", payload.events.length+" 次实际工具调用 · 不含模拟握手或提交事件 · 返回时刻和耗时未记录");
    get("run-finish").hidden=false;get("run-finish").dataset.status="annotation_archived";
    show(0);
    window.dispatchEvent(new CustomEvent("pixel-mode", {detail:{mode:"annotation"}}));
  };
  window.seekAnnotationEvidence = (caseId,evidenceId) => {
    if(run?.status!=="annotation_archived") return false;
    const index=events.findIndex(e=>e.case_id===caseId && e.tool==="read_record" && e.result?.record?.evidence_id===evidenceId);
    if(index<0)return false;seek(index);get("ward").scrollIntoView({block:"start"});return true;
  };
  window.pixelWorkbenchReady = setup();
  // resetRoom runs before setup first awaits; archive replay does not depend on clinical catalogue.
  window.pixelWorkbenchShellReady = Promise.resolve();
})();
