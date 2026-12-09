/* Read-only coverage view. Candidate aliases do not create clinical sessions. */
(() => {
  const get = id => document.getElementById(id);
  let rows = [];
  function node(tag, value) { const n = document.createElement(tag); n.textContent = value; return n; }
  function detail(row) {
    const box = get('audit-detail'); box.replaceChildren(); box.hidden = false;
    box.append(node('h3', row.candidate_id + ' · 待核验的证据缺口'));
    box.append(node('p', '既往 VTE：' + row.prior_vte_screen + '。关键词或编码命中不等于确诊。'));
    if ('arrival_assumption_visible' in row) box.append(node('p', '分诊 · 严格策略排除无独立时间戳的记录。假设入急诊时可见：' + (row.arrival_assumption_visible ? '有匹配记录。' : '无可见记录。')));
    if (row.pilot_ranges) box.append(node('p', row.pilot_slot + ' 技术初核 · Wells 范围：严格 ' + row.pilot_ranges.strict.join('–') + '；分诊敏感性 ' + row.pilot_ranges.triage_arrival.join('–') + '。首单与适用性待独立审核。'));
    const gaps = node('ul', '');
    for (const gap of row.gaps || []) gaps.append(node('li', gap));
    box.append(gaps, node('p', (['PE-R006','PE-R036','PE-R133'].includes(row.candidate_id) ? '此候选已加入下方探索接诊目录，尚未核验。' : '此编号属于全量复核队列，尚未加入下方接诊目录。') + '当前文书可能只有影像报告；分诊可见数按研究代理时间计算。'));
  }
  function render() {
    const selected = rows.filter(r => !get('audit-filter').value || r.pathway === get('audit-filter').value);
    get('audit-count').textContent = selected.length + ' 次候选 · 按证据覆盖优先排列，点击编号查看缺口';
    get('audit-rows').replaceChildren(); get('audit-detail').hidden = true;
    for (const row of selected) {
      const tr = node('tr', ''); const td = node('td', ''); const button = node('button', row.candidate_id);
      button.type = 'button'; button.className = 'audit-link'; button.onclick = () => detail(row); td.append(button); tr.append(td);
      const status = !row.projection_valid ? '时间窗口异常' : row.status === 'aortic_exclusion_lead' ? '主动脉排除线索' : row.status === 'intent_review_required' ? '检查意图待核' : '决策点待核';
      for (const value of [row.pathway, row.current_original_notes, row.triage_rows + ' / ' + row.visible_triage_rows, row.historical_code_leads, status]) tr.append(node('td', value));
      get('audit-rows').append(tr);
    }
  }
  async function load() {
    const button = get('refresh-audit'); button.disabled = true;
    try {
      const response = await fetch('/api/reassessment', {cache: 'no-store'});
      if (!response.ok) throw new Error('未能读取复查资料');
      const data = await response.json(); const s = data.summary;
      rows = data.candidates;
      get('audit-metrics').replaceChildren();
      for (const [label, value] of [['患者包已扫描', s.discovery.packages], ['候选就诊', s.total_candidates], ['两条 PE 检查入口', s.status_counts.decision_review_required], ['原抽样接诊目录', data.original_cases ?? data.live_cases]]) {
        const item = node('div', ''); item.append(node('strong', value), node('span', label)); get('audit-metrics').append(item);
      }
      get('audit-scope').textContent = '全部候选：' + s.with_triage + ' 次有分诊资料，' + s.with_visible_triage + ' 次按代理规则可见；' + s.with_current_original_notes + ' 次有当前原始文书；' + s.with_historical_codes + ' 次有历史编码线索；' + s.invalid_time_windows + ' 次时间窗口异常。具名目标医嘱候选：' + s.with_named_order_candidates + ' 次。';
      get('audit-status').textContent = '复查结果更新于 ' + new Date(data.updated_at * 1000).toLocaleString('zh-CN', {timeZone: 'Asia/Shanghai'}) + '（北京时间）。接诊目录包含原抽样及新增探索候选；探索候选尚未核验，历史回放保持原样。';
      get('audit-content').hidden = false; render();
    } catch (error) {
      get('audit-status').textContent = '复查结果暂不可用，请确认本机服务和复查输出已更新。';
    } finally { button.disabled = false; }
  }
  get('audit-filter').addEventListener('change', render);
  get('refresh-audit').addEventListener('click', load);
  load();
})();
