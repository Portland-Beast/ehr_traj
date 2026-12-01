(() => {
  "use strict";
  const get = id => document.getElementById(id);
  const {stations, appearance, pathwayLabels, validate} = window.realReplayUI;
  const scene = get("scene");
  const detail = document.querySelector(".detail");
  const parts = ["selectors","case-context","scene","steps","screening"];
  let cases = [], current = null, position = 0, timer = null;

  function node(tag, text, className) {
    const element = document.createElement(tag);
    element.textContent = text;
    if (className) element.className = className;
    return element;
  }
  function icon(name) {
    const symbol = document.createElement("i");
    symbol.dataset.icon = name;
    symbol.setAttribute("aria-hidden", "true");
    return symbol;
  }
  function pause() {
    clearInterval(timer);
    timer = null;
    get("play").lastElementChild.textContent = "播放";
    get("play").firstElementChild.dataset.icon = "play";
    get("play").setAttribute("aria-pressed", "false");
  }
  function unavailable(title, message, buildLocally = true) {
    pause();
    for (const id of parts) get(id).hidden = true;
    get("data-title").textContent = title;
    get("data-message").textContent = message;
    get("data-help").hidden = !buildLocally;
    get("data-state").hidden = false;
  }

  function showSources(event) {
    const result = get("result");
    result.replaceChildren();
    for (const source of event.sources) {
      const row = node("div", "", "record");
      row.append(node("b", source.id + " · " + source.source), node("p", source.text));
      result.append(row);
    }
    if (!event.sources.length) result.append(node("p","本步没有可定位的源记录。"));
    const first = event.sources[0];
    get("excerpt").hidden = !first;
    get("excerpt-type").textContent = first?.source || "";
    get("excerpt-ref").textContent = first?.id || "";
    get("excerpt-text").textContent = first?.text || "";
    get("return-count").textContent = event.sources.length + " 条依据";
  }

  function selectStep(index) {
    if (!current) return;
    position = Math.max(0, Math.min(index, current.events.length - 1));
    const event = current.events[position];
    const number = String(position + 1).padStart(2,"0");
    const total = current.events.length;
    const review = event.kind === "review";
    get("scrubber").value = position + 1;
    get("scrubber").style.setProperty("--progress", (total > 1 ? 100 * position / (total - 1) : 100) + "%");
    get("scrubber").setAttribute("aria-valuetext", "第 " + (position + 1) + " 步：" + event.title);
    get("counter").textContent = (position + 1) + " / " + total;
    get("clock").textContent = event.time || (review ? "回顾性复核" : "记录时间未知");
    get("clock").title = event.timeLabel;
    get("event-time-kind").textContent = event.timeLabel;
    get("step-tag").textContent = "STEP " + number;
    get("place").textContent = stations[event.station];
    get("action").textContent = event.title;
    get("intent").textContent = event.intent;
    get("finding").textContent = event.finding;
    get("bubble-action").textContent = event.shortLabel;
    get("bubble-finding").textContent = event.evidenceLabel;
    const look = appearance(event);
    get("bubble-icon").dataset.icon = look.icon;
    get("closeup-caption").textContent = look.caption;
    get("finding-icon").dataset.icon = review ? "file" : "signal";
    get("status").textContent = review ? "回顾性复核" : "源表记录";
    detail.dataset.outcome = event.outcome || "normal";
    scene.dataset.location = event.station;
    scene.dataset.activity = event.activity;
    get("room").setAttribute("aria-label", "阅档动作示意。" + stations[event.station] + "。" + event.title + "。" + event.evidenceLabel);
    for (const label of document.querySelectorAll(".station-strip [data-station]")) {
      if (label.dataset.station === event.station) label.setAttribute("aria-current","location");
      else label.removeAttribute("aria-current");
    }
    document.querySelectorAll("#timeline .step").forEach((button,i) => {
      if (i === position) button.setAttribute("aria-current","step");
      else button.removeAttribute("aria-current");
    });
    get("prev").disabled = position === 0;
    get("next").disabled = position === total - 1;
    showSources(event);
    window.drawRoom(event);
    if (position === total - 1) pause();
  }

  function navigate(index) { pause(); selectStep(index); }
  function play() {
    if (!current || current.events.length < 2) return;
    if (position === current.events.length - 1) selectStep(0);
    get("play").lastElementChild.textContent = "暂停";
    get("play").firstElementChild.dataset.icon = "pause";
    get("play").setAttribute("aria-pressed","true");
    timer = setInterval(() => selectStep(position + 1), 4800);
  }

  function loadCase() {
    pause();
    current = cases.find(item => item.id === get("case").value);
    const timeline = get("timeline");
    timeline.replaceChildren();
    get("case-heading").textContent = "就诊 " + current.id + " · " + pathwayLabels[current.pathway];
    get("scrubber").max = current.events.length;
    get("play").disabled = current.events.length < 2;
    get("restart").disabled = current.events.length < 2;
    let list, lastKind;
    current.events.forEach((event,i) => {
      if (event.kind !== lastKind) {
        const group = node("section", "", "timeline-group");
        const title = event.kind === "review" ? "回顾性复核" : "病历记录";
        list = node("div", "", "step-list");
        group.setAttribute("aria-label",title);
        group.append(node("h3",title),list);
        timeline.append(group);
        lastKind = event.kind;
      }
      const button = node("button", "", "step");
      button.type = "button";
      const top = node("span", "", "step-top");
      top.append(node("span",String(i+1).padStart(2,"0"),"step-num"),icon(appearance(event).icon));
      button.append(top,node("span",event.shortLabel));
      button.setAttribute("aria-label","第 " + (i+1) + " 步：" + event.title);
      button.addEventListener("click",() => navigate(i));
      list.append(button);
    });
    selectStep(0);
  }

  function filterCases() {
    const pathway = get("pathway").value;
    const previous = get("case").value;
    const visible = cases.filter(item => !pathway || item.pathway === pathway);
    get("case").replaceChildren(...visible.map(item => new Option("就诊 " + item.id,item.id)));
    if (visible.some(item => item.id === previous)) get("case").value = previous;
    loadCase();
  }

  function initialize() {
    const pack = window.EHR_REAL_REPLAYS;
    if (!validate(pack)) {
      unavailable("本机回放数据格式不匹配","请用当前项目的生成命令重新核对病例并生成索引。");
      return;
    }
    cases = pack.cases;
    const filters = get("pathway");
    filters.add(new Option("全部入口 · " + cases.length,""));
    for (const [pathway,label] of Object.entries(pathwayLabels)) {
      const count = cases.filter(item => item.pathway === pathway).length;
      if (count) filters.add(new Option(label + " · " + count,pathway));
    }
    const dispositions = new Map();
    for (const item of cases) dispositions.set(item.disposition,(dispositions.get(item.disposition) || 0) + 1);
    get("cohort-count").textContent = cases.length + " 次就诊";
    get("cohort-summary").textContent = "本机已筛查 " + cases.length + " 次就诊。技术筛查结果为" +
      [...dispositions].map(([label,count]) => label + " " + count + " 次").join("、") + "。临床纳入待人工复核。";
    for (const id of parts) get(id).hidden = false;
    get("data-state").hidden = true;
    filterCases();
  }

  get("pathway").addEventListener("change",filterCases);
  get("case").addEventListener("change",loadCase);
  get("next").addEventListener("click",() => navigate(position + 1));
  get("prev").addEventListener("click",() => navigate(position - 1));
  get("restart").addEventListener("click",() => { navigate(0); play(); });
  get("play").addEventListener("click",() => timer ? pause() : play());
  get("scrubber").addEventListener("input",() => navigate(Number(get("scrubber").value) - 1));
  if (location.protocol === "file:" || ["localhost","127.0.0.1","[::1]"].includes(location.hostname)) {
    const script = document.createElement("script");
    script.src = "../local_work/real-replay/cases.js";
    script.onload = initialize;
    script.onerror = () => unavailable("本机尚未加载真实病例","就诊明细仅保存在获授权设备的本地目录。请先生成本机回放索引。");
    document.body.append(script);
  } else {
    unavailable("请在获授权的本机打开回放","通过本地文件打开 replay/records.html，或使用本机回环地址。远程页面只提供项目界面。",false);
  }
})();
