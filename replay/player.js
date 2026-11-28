(() => {
  const $ = id => document.getElementById(id);
  const choices = {d_dimer_first:"先查 D-dimer",direct_ctpa:"直接做 CTPA",abstain:"弃答"};
  const errorText = {after_decision_time:"请求将模拟时间推过决策截止点。时钟保持在上一时刻。",
    visit_not_visible:"该就诊在本会话不可见。"};
  const labels={read_current:"读取当前病历",advance_time:"推进时间",list_history:"列出既往就诊",
    search_history:"检索既往病史",lookup_guidance:"查询指南",submit_answer:"提交选择"};
  function label(e) {
    if(e.tool==="search_history")return e.arguments.query==="*"?"阅读既往记录":"检索 DVT";
    if(e.tool==="advance_time"&&e.arguments.to_decision)return "到达决策时刻";
    if(e.status==="denied")return "越界请求被拒";
    return labels[e.tool] || e.tool;
  }
  function node(tag,text,className) {
    const el=document.createElement(tag);el.textContent=text;
    if(className)el.className=className;return el;
  }
  function paragraph(text) { $("result").append(node("p",text)); }
  function record(title,body) {
    const section=node("div","","record");section.append(node("b",title),node("p",body));$("result").append(section);
  }
  let run,position=0,timer=null;
  function display(e) {
    const data=e.result;
    $("result").replaceChildren();
    if(e.status!=="ok") {
      record(data.error,errorText[data.error] || "请求未完成。");return;
    }
    if(Array.isArray(data.records)) {
      if(!data.records.length)paragraph(e.arguments.query==="DVT"?"当前可见病史未检索到 DVT 记录。":"此条件下没有可返回的记录。");
      for(const row of data.records)record(row.evidence_id+" · "+row.visit_id+" · 可见于 "+row.available_at.slice(0,16).replace("T"," "),row.text);
    } else if(e.tool==="list_history") {
      paragraph(data.visit_ids.length?"允许查阅的既往就诊："+data.visit_ids.join("、"):"当前条件仅开放本次就诊。");
    } else if(e.tool==="advance_time") {
      paragraph(data.at_decision?"已到达决策时刻，可以提交选择。":"已推进 "+e.arguments.minutes+" 分钟，可再次读取本次病历。");
    } else if(e.tool==="lookup_guidance") {
      paragraph("NICE NG158 · "+data.edition);
      for(const p of data.passages)record(p.id,p.text);
    } else if(e.tool==="submit_answer") {
      paragraph("脚本提交："+choices[e.arguments.choice]+"。");
      if(e.arguments.wells_score!==undefined) {
        paragraph("提交的 Wells 分数："+e.arguments.wells_score+"。引用证据："+e.arguments.evidence_ids.join("、")+"。");
      }
      paragraph("EHR 已确认收件，本次会话结束。");
    }
  }
  function selectStep(index) {
    position=Math.max(0,Math.min(run.events.length-1,index));
    const e=run.events[position];
    $("counter").textContent=(position+1)+" / "+run.events.length;
    $("scrubber").value=position+1;
    $("clock").textContent=e.sim_time.slice(0,10)+" · "+e.sim_time.slice(11,19);
    $("clock").dateTime=e.sim_time;$("clock").title="模拟时间（UTC）";$("method").textContent=e.tool;
    $("action").textContent=label(e);$("arguments").textContent=JSON.stringify(e.arguments,null,2);
    $("status").textContent=e.status==="ok"?"成功":e.status==="denied"?"已拒绝":"错误";
    $("status").className=e.status==="ok"?"":"denied";
    $("prev").disabled=position===0;$("next").disabled=position===run.events.length-1;
    [...$("timeline").children].forEach((b,i)=> i===position?b.setAttribute("aria-current","step"):b.removeAttribute("aria-current"));
    display(e);$("result").scrollTop=0;window.drawRoom(e.tool,e.status);
    if(position===run.events.length-1)pause();
  }
  function pause() {clearInterval(timer);timer=null;$("play").textContent="播放";$("play").setAttribute("aria-pressed","false");}
  function play() {
    if(position===run.events.length-1)selectStep(0);
    $("play").textContent="暂停";$("play").setAttribute("aria-pressed","true");
    timer=setInterval(()=>selectStep(position+1),1800);
  }
  function load() {
    pause();
    const source=window.EHR_DEMOS.find(r=>r.case_id===$("case").value&&r.history_condition===$("condition").value);
    run={...source,events:[...source.events].sort((a,b)=>a.sequence-b.sequence)};
    $("scrubber").max=run.events.length;$("timeline").replaceChildren();
    run.events.forEach((e,i)=>{
      const b=node("button","","step");b.type="button";
      b.append(node("span",String(e.sequence).padStart(2,"0"),"step-num"),node("span",label(e)));
      b.onclick=()=>{pause();selectStep(i);};$("timeline").append(b);
    });
    selectStep(0);
  }
  $("case").onchange=load;$("condition").onchange=load;
  $("next").onclick=()=>{pause();selectStep(position+1);};
  $("prev").onclick=()=>{pause();selectStep(position-1);};
  $("restart").onclick=()=>{pause();selectStep(0);play();};
  $("play").onclick=()=>timer?pause():play();
  $("scrubber").oninput=()=>{pause();selectStep(Number($("scrubber").value)-1);};
  load();
})();
