/* The workbench reads the sealed real annotation run; it never fabricates calls. */
(() => {
  'use strict';
  const get=id=>document.getElementById(id);
  const el=(tag,text,cls)=>{const n=document.createElement(tag);if(text!=null)n.textContent=String(text);if(cls)n.className=cls;return n;};
  const local=['127.0.0.1','localhost','[::1]'].includes(location.hostname)&&['http:','https:'].includes(location.protocol);
  let summary=null, mode='clinical', loadToken=0, viewToken=0;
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
  async function trajectory(caseId,visit){
    const token=++viewToken;const section=get('demo-trajectory');section.hidden=false;
    get('demo-trajectory-title').textContent=caseId+' · 完整患者轨迹';get('demo-trajectory-status').textContent='正在读取轨迹…';get('demo-visit-nav').replaceChildren();get('demo-visit').replaceChildren();
    try{const result=await api('/api/demo/trajectory/'+encodeURIComponent(caseId));if(token!==viewToken)return;const data=result.trajectory;get('demo-trajectory-status').textContent=data.encounters.length+'次就诊 · '+data.event_count+'条临床事件 · 时间以首次就诊当日零点为参照';for(const v of data.encounters){const button=el('button',v.id,'quiet-button');button.type='button';button.dataset.visit=v.id;button.onclick=()=>renderVisit(data,v.id);get('demo-visit-nav').append(button);}if(data.notes.some(n=>n.visit_id==null)||data.event_preview.some(n=>n.visit_id==null)){const b=el('button','患者级 · 未唯一归属','quiet-button');b.type='button';b.dataset.visit='patient-level';b.onclick=()=>renderVisit(data,'patient-level');get('demo-visit-nav').append(b);}renderVisit(data,visit||data.encounters[0].id);section.scrollIntoView({block:'start'});}catch(e){if(token===viewToken)get('demo-trajectory-status').textContent=e.message;}
  }
  function render(data){
    get('demo-metrics').replaceChildren();for(const [label,value] of [['真实工具调用',data.receipt.calls],['工具失败',data.receipt.failed_calls],['历史相关节点',data.receipt.nodes],['完整患者轨迹',data.trajectories.length]]){const item=el('div');item.append(el('strong',value),el('span',label));get('demo-metrics').append(item);}
    get('demo-status').textContent='真实 Codex 标注 agent · '+data.run.id+' · 已完成并封存 · CLI工具运行 · 精确模型版本未暴露。';
    get('demo-nodes').replaceChildren();
    for(const n of data.nodes){const card=el('article',null,'demo-node');card.append(el('h4',n.case_id+' · '+n.title),el('p',n.question),el('p',n.history_influence));const controls=el('div',null,'demo-actions');const visit=el('button','查看目标就诊 '+n.target_trajectory_visit,'quiet-button');visit.type='button';visit.onclick=()=>trajectory(n.case_id,n.target_trajectory_visit);controls.append(visit);for(const e of new Map([...(n.history_evidence||[]),...(n.current_context?.current_evidence||[])].map(e=>[e.evidence_id,e])).values()){const button=el('button',(e.visit_id==='current'?'阅读当前证据 ':'阅读历史证据 ')+e.evidence_id,'quiet-button');button.type='button';button.onclick=()=>readEvidence(n.case_id,e);controls.append(button);}card.append(controls);const gaps=el('details');gaps.append(el('summary','指南依据与证据缺口'));gaps.append(el('p',(n.guideline_ids||[]).join('、')));for(const g of n.gaps||[])gaps.append(el('p',g));gaps.append(el('p','状态：支持阶段展示；参考检查仍待核。实际检查与后续结果不是参考答案。'));card.append(gaps);get('demo-nodes').append(card);}
    const journeys=el('div',null,'demo-actions');for(const t of data.trajectories){const b=el('button',t.case_id+' 全部'+t.encounters+'次就诊','quiet-button');b.type='button';b.onclick=()=>trajectory(t.case_id);journeys.append(b);}get('demo-nodes').append(journeys);
    if(data.agent_output){const d=el('details');d.append(el('summary','查看模型原始结构化输出（封存版）'));d.addEventListener('toggle',()=>{if(d.open&&d.childElementCount===1)d.append(el('pre',JSON.stringify(data.agent_output,null,2)));});get('demo-nodes').append(d);}
  }
  async function loadDemo(scroll = true) {
    if (!summary) return;
    const token = ++loadToken;
    get('demo-start').disabled = true;
    get('demo-status').textContent = '正在读取真实调用日志…';
    try {
      await window.pixelWorkbenchShellReady;
      const data = await api('/api/demo/events');
      if (token !== loadToken) return;
      window.loadAnnotationDemo({run: summary.run, events: data.events});
      mode = 'annotation';
      get('demo-results').hidden = false;
      const url = new URL(location.href);
      url.searchParams.delete('live');
      url.searchParams.set('demo', summary.run.id);
      url.hash = 'ward';
      history.replaceState(null, '', url);
      get('demo-status').textContent = '已载入本次阶段展示的封存运行，共 ' + data.events.length + ' 次真实调用。可查看日志和对应证据。';
      if (scroll) get('ward').scrollIntoView({block: 'start'});
    } catch (error) {
      if (token === loadToken) get('demo-status').textContent = '无法打开演示：' + error.message;
    } finally {
      get('demo-start').disabled = false;
    }
  }
  window.addEventListener('pixel-mode',e=>{mode=e.detail.mode;if(mode==='clinical'){loadToken++;viewToken++;get('demo-results').hidden=true;get('demo-trajectory').hidden=true;get('demo-record').hidden=true;}else get('demo-results').hidden=false;});
  get('demo-start').onclick=()=>loadDemo();get('demo-close-trajectory').onclick=()=>{viewToken++;get('demo-trajectory').hidden=true;};
  async function setupDemo() {
    if (!local) {
      get('demo-status').textContent = '请启动本机诊室服务，再从 http://127.0.0.1:8765/ 打开真实演示。';
      return;
    }
    await window.pixelWorkbenchShellReady;
    try {
      summary = await api('/api/demo');
      render(summary);
      get('demo-start').disabled = false;
      const params = new URLSearchParams(location.search);
      const requested = params.get('demo');
      if (requested !== null && requested !== summary.run.id) {
        get('demo-status').textContent = '未找到指定的真实演示运行。';
        return;
      }
      if (requested || params.get('live') !== '1') await loadDemo(false);
    } catch (error) {
      get('demo-status').textContent = '真实演示暂不可用：' + error.message;
    }
  }

  setupDemo();
})();
