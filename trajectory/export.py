"""Offline, source-linked Chinese overview; no network or executable patient content."""
from html import escape


def render(data):
    def fmt(seconds):
        if seconds is None:
            return '未知'
        days, remainder = divmod(int(seconds//1),86400)
        return f'第{days}天 {remainder//3600:02}:{remainder%3600//60:02}'
    notes = sorted(data['notes'],key=lambda n:(n['event_at'] is None,n['event_at'] or 0,n['id']))
    def document(n):
        return '<details id="'+escape(n['id'],quote=True)+'"><summary>'+escape(n['id']+' · '+fmt(n['event_at'])+' · 可用 '+fmt(n['available_at']))+'</summary><pre>'+escape(n['text'])+'</pre></details>'
    visits=''
    for v in data['encounters']:
        related=[n for n in notes if n['visit_id']==v['id']]
        samples=[e for e in data['event_preview'] if e['visit_id']==v['id']]
        preview='<details><summary>结构化临床事件抽样（每来源首末各3条，完整明细见事件索引）</summary><ul>'+''.join('<li>'+escape(fmt(e['event_at'])+' · '+e['source_table']+' · '+e['label']+' '+e['value']+' '+e['unit']+' '+e['status']+' · '+e['precision']+' · 来源 '+e['id'])+'</li>' for e in samples)+'</ul></details>' if samples else ''
        visits+='<section id="'+v['id']+'"><h2>'+escape(v['id']+' '+v['kind']+' · '+fmt(v['start'])+' 至 '+fmt(v['end']))+'</h2><p>'+str(data['events_by_visit'].get(v['id'],0))+' 条临床事件；'+str(len(v['ed_intervals']))+' 个急诊区间；'+str(len(v['icu_intervals']))+' 个ICU区间。</p>'+preview+''.join(document(n) for n in related)+'</section>'
    loose=[n for n in notes if n['visit_id'] is None]
    if loose:
        visits+='<section><h2>患者级：未唯一关联就诊的文书</h2>'+''.join(document(n) for n in loose)+'</section>'
    return '''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>真实纵向轨迹</title><style>body{max-width:1100px;margin:auto;padding:24px;font:16px/1.65 system-ui;color:#213134;background:#fafbf9}section{border-top:1px solid #ccd5d5;margin-top:24px}h1{font-size:26px}h2{font-size:20px}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 monospace}summary{cursor:pointer;padding:8px}details{border-bottom:1px solid #dde3e3}nav{display:flex;flex-wrap:wrap;gap:14px}a{color:#126268}</style><h1>'''+escape(data['case'])+' · 真实患者纵向轨迹</h1><p>本地授权研究视图，包含后续结果，不可直接作为决策时agent输入。仅代表所提供患者包；长空档不能理解为没有就医。</p><p>'+str(len(data['encounters']))+'次就诊，'+str(data['event_count'])+'条临床事件，'+str(data['source_row_count'])+'条来源行。时间相对首次就诊当日零点；未知发布不补造。</p><nav>'+''.join('<a href="#'+v['id']+'">'+v['id']+'</a>' for v in data['encounters'])+'</nav><p><a href="trajectory.json">结构化轨迹与覆盖</a> · <a href="events.jsonl.gz">全部事件索引</a> · <a href="sources.jsonl.gz">受限原始来源行（勿公开）</a></p>'+visits+'</html>'
