/* The workbench reads the sealed real annotation run; it never fabricates calls. */
(() => {
  'use strict';
  const get=id=>document.getElementById(id);
  const params = new URLSearchParams(location.search);
  const requested = params.get('demo');
  if (requested === null) return;
  const caseId = params.get('case');
  if (!caseId) {
    location.replace('./#replay-entry');
    return;
  }
  const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=String(text);if(cls)n.className=cls;return n;};
  const local=['127.0.0.1','localhost','[::1]'].includes(location.hostname)&&['http:','https:'].includes(location.protocol);
  let viewToken=0;
  async function api(path){const r=await fetch(path,{cache:'no-store'});if(!r.ok){const b=await r.json().catch(()=>({}));throw Error(b.error||'无法读取真实运行');}return r.json();}
  function clock(value){if(value==null)return '未知';const seconds=Math.floor(value),days=Math.floor(seconds/86400),rem=seconds-days*86400;return '第'+days+'天 '+String(Math.floor(rem/3600)).padStart(2,'0')+':'+String(Math.floor(rem%3600/60)).padStart(2,'0');}
  function note(record){const box=el('div',null,'demo-note');box.append(el('p',[record.id||record.evidence_id,record.source_table||record.source_locator,'发生 '+clock(record.event_at),'可用 '+clock(record.available_at)].filter(Boolean).join(' · ')),el('pre',record.text||''));return box;}
  async function readEvidence(caseId,evidence){
    const token=++viewToken;get('demo-record').hidden=false;get('demo-record-body').replaceChildren(el('p','正在读取已核对原文…'));
    window.seekAnnotationEvidence?.(caseId,evidence.evidence_id);
    try{const result=await api('/api/demo/record?'+new URLSearchParams({case:caseId,source_ref:evidence.source_ref}));if(token!==viewToken)return;get('demo-record-title').textContent=caseId+' · '+evidence.evidence_id+' 原文';get('demo-record-body').replaceChildren(el('p','本节点引用片段：'+evidence.excerpt),el('p','下方原文时间以患者首次就诊当日零点为参照；播放器 T± 时间以目标就诊起点为参照。','demo-caution'),note(result.record));get('demo-record').scrollIntoView({block:'start'});}catch(e){if(token===viewToken)get('demo-record-body').replaceChildren(el('p',e.message));}
  }
  function renderVisit(data,id){
    const patientLevel=id==='patient-level';const v=patientLevel?{id:'患者级',kind:'未唯一归属的记录'}:data.encounters.find(x=>x.id===id);if(!v)return;
    get('demo-visit-nav').querySelectorAll('button').forEach(b=>b.setAttribute('aria-current',b.dataset.visit===id?'true':'false'));
    const box=get('demo-visit');box.replaceChildren(el('h4',patientLevel?'患者级 · 未唯一归属的记录（不计作额外就诊）':v.id+' · '+v.kind+' · '+clock(v.start)+' 至 '+clock(v.end)));
    box.append(el('p','回顾性完整病程，包含后续结果；不能直接作为决策时输入。页面事件为每来源首末抽样，未知发布时间保持未知。','demo-caution'));
    const events=data.event_preview.filter(x=>patientLevel?x.visit_id==null:x.visit_id===id);
    if(events.length){const details=el('details'),list=el('ul');details.append(el('summary','查看结构化事件抽样（'+events.length+'条）'));for(const e of events)list.append(el('li',[clock(e.event_at),e.label,e.value,e.unit,e.status,e.id].filter(x=>x!==''&&x!=null).join(' · ')));details.append(list);box.append(details);}
    for(const n of data.notes.filter(n=>patientLevel?n.visit_id==null:n.visit_id===id)){const d=el('details');d.append(el('summary',n.id+' · '+clock(n.event_at)),note(n));box.append(d);}
  }
  function renderTrajectory(data) {
    const nav = get('demo-visit-nav');
    const addVisit = (id, label) => {
      const button = el('button', label, 'quiet-button');
      button.type = 'button';
      button.dataset.visit = id;
      button.onclick = () => renderVisit(data, id);
      nav.append(button);
    };
    for (const visit of data.encounters) addVisit(visit.id, visit.id);
    if (data.notes.some(n => n.visit_id == null) || data.event_preview.some(e => e.visit_id == null)) {
      addVisit('patient-level', '患者级 · 未唯一归属');
    }
    get('demo-trajectory-title').textContent = caseId + ' · 就诊明细';
    get('demo-trajectory-status').textContent = data.encounters.length + ' 次就诊，时间以首次就诊当日零点为参照。';
    get('demo-show-trajectory').hidden = false;
    get('demo-show-trajectory').onclick = () => openVisit(data, data.encounters[0].id);
  }
  function openVisit(data, id) {
    const section = get('demo-trajectory');
    section.hidden = false;
    renderVisit(data, id);
    section.scrollIntoView({block:'start'});
  }
  function decisionAnalysis(data) {
    const analysis = el('div', null, 'decision-analysis');
    for (const node of data.nodes) {
      const card = el('article', null, 'demo-node');
      card.append(el('h4', node.title), el('p', node.question), el('p', node.history_influence));
      if (node.guideline_rationale) card.append(el('p', node.guideline_rationale));
      const actions = el('div', null, 'demo-actions');
      const visit = el('button', '查看目标就诊 ' + node.target_trajectory_visit, 'quiet-button');
      visit.type = 'button';
      visit.onclick = () => openVisit(data.trajectory, node.target_trajectory_visit);
      actions.append(visit);
      const evidence = [...(node.history_evidence || []), ...(node.current_context?.current_evidence || [])];
      for (const item of new Map(evidence.map(e => [e.evidence_id, e])).values()) {
        const button = el('button', '阅读证据 ' + item.evidence_id, 'quiet-button');
        button.type = 'button';
        button.onclick = () => readEvidence(caseId, item);
        actions.append(button);
      }
      const gaps = el('details');
      gaps.append(el('summary', '指南依据与证据缺口'), el('p', (node.guideline_ids || []).join('、')));
      for (const gap of node.gaps || []) gaps.append(el('p', gap));
      card.append(actions, gaps);
      analysis.append(card);
    }
    return analysis;
  }
  get('demo-close-trajectory').onclick = () => { get('demo-trajectory').hidden = true; };
  async function setupDemo() {
    get('agent-demo').hidden = false;
    const home = get('home-nav');
    home.removeAttribute('aria-current');
    home.href = './#replay-entry';
    home.textContent = '选择轨迹';
    get('replay-nav').href = '#ward';
    get('replay-nav').setAttribute('aria-current', 'page');
    if (!local) {
      get('demo-status').textContent = '请启动本机诊室服务，再从首页打开封存回放。';
      return;
    }
    try {
      const replay = await api('/api/demo/case/' + encodeURIComponent(caseId));
      if (requested !== replay.run.id) {
        get('demo-status').textContent = '未找到指定的真实演示运行。';
        return;
      }
      const visits = replay.events.length ? [] : replay.trajectory.encounters.map(visit => ({
        id: visit.id, kind: visit.kind, start: clock(visit.start), end: clock(visit.end),
        events: replay.trajectory.events_by_visit[visit.id] ?? 0,
        notes: replay.trajectory.notes.filter(note => note.visit_id === visit.id).length
      }));
      window.loadArchiveReplay({...replay, visits, analysis:decisionAnalysis(replay)});
      get('demo-status').textContent = replay.trajectory.encounters.length + ' 次就诊' +
        (replay.events.length ? ' · ' + replay.events.length + ' 次封存工具调用' : ' · 纵向就诊时间线');
      renderTrajectory(replay.trajectory);
    } catch (error) {
      get('demo-status').textContent = '真实演示暂不可用：' + error.message;
    }
  }

  setupDemo();
})();
