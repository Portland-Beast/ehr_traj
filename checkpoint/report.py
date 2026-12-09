"""Build a private evidence-first report from completed checkpoint artifacts."""
import argparse
import hashlib
import html
import json
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'local_work/checkpoint'

def read(path): return json.loads(path.read_text())
def build(run):
    baseline=read(OUT/'baseline.json')
    check=read(OUT/'trajectories/S11/check.json')
    annotation=OUT/'annotation'/run
    manifest=read(annotation/'manifest.json'); receipt=read(annotation/'receipt.json')
    decisions=read(OUT/'decisions.json')
    nodes=decisions['nodes']
    supported=[n for n in nodes if n['status']=='supported_for_demo']
    if not 3<=len(supported)<=5: raise ValueError('need 3–5 independently supported decision nodes')
    trajectories={case:read(OUT/'trajectories'/case/'check.json') for case in ['S11']+[n['case_id'] for n in supported]}
    if any(t['status']!='passed' for t in trajectories.values()): raise ValueError('trajectory check failed')
    if hashlib.sha256((annotation/'output.json').read_bytes()).hexdigest()!=receipt['output_sha256']:
        raise ValueError('sealed actual agent output changed')
    calls=[json.loads(line) for line in (annotation/'calls.jsonl').read_text().splitlines()]
    if len(calls)!=receipt['calls']: raise ValueError('call count changed after receipt')
    reviews={p.stem:read(p) for p in sorted((OUT/'reviews').glob('*.json'))}
    manifest['final_code_hashes']={str(p.relative_to(ROOT)):hashlib.sha256(p.read_bytes()).hexdigest()
                                   for directory in ('annotation','checkpoint','trajectory')
                                   for p in sorted((ROOT/directory).glob('*.py'))}
    manifest['trajectory_manifests']={case:read(OUT/'trajectories'/case/'trajectory.json')['manifest'] for case in trajectories}
    manifest['actual_calls_sha256']=hashlib.sha256((annotation/'calls.jsonl').read_bytes()).hexdigest()
    manifest['sealed_output_sha256']=receipt['output_sha256']
    manifest['actual_agent_task']='/root/annotation_run'
    (annotation/'delivery-manifest.json').write_text(json.dumps(manifest,ensure_ascii=False,indent=2)+'\n')
    (annotation/'delivery-manifest.json').chmod(0o600)
    coverage=baseline['coverage']
    summary=dict(scope='Expected Progress; not a completed formal benchmark',coverage=coverage,
                 trajectory_case='S11',trajectory_check=check,trajectories=trajectories,decision_nodes=len(supported),
                 reference_answers=sum(n.get('reference_choice') is not None for n in nodes),
                 actual_annotation_run=run,actual_calls=receipt['calls'],
                 failed_calls=receipt['failed_calls'],model=manifest['model'],
                 model_version_verified=manifest['model_version_verified'],
                 independent_reviews=list(reviews),reviews=reviews,
                 limitations=['首个目标医嘱及完整Wells/适用性未全部核实，不能作为正式评分题。',
                              '独立agent技术/证据复核不替代两位临床审阅人的独立签署。',
                              '节点展示潜在历史影响，不证明准确率增益或阈值跨越。',
                              '运行模型来自Codex协作agent；精确底层模型版本未向工具暴露。',
                              '四agent三条件比较、患者级数据集划分与正式评分尚待开展。'])
    (OUT/'summary.json').write_text(json.dumps(summary,ensure_ascii=False,indent=2)+'\n')
    esc=lambda s:html.escape(str(s))
    node_html=''
    for node in supported:
        node_html+='<article><h3>'+esc(node.get('title',node.get('question',node['case_id'])))+'</h3>'
        target=node.get('target_trajectory_visit','')
        node_html+='<p>病例：'+esc(node['case_id'])+'；状态：仅支持阶段展示，参考检查待核。 <a href="trajectories/'+esc(node['case_id'])+'/index.html'+('#'+esc(target) if target else '')+'">打开该患者目标就诊</a></p>'
        node_html+='<p><b>问题：</b>'+esc(node['question'])+'</p><p><b>历史如何影响：</b>'+esc(node['history_influence'])+'</p>'
        for evidence in node.get('history_evidence',[]):
            node_html+='<blockquote>'+esc(evidence['excerpt'])+'<br><small>'+esc(evidence['evidence_id'])+'；发生 '+esc(evidence['event_at'])+'；可用 '+esc(evidence['available_at'])+'</small></blockquote>'
        node_html+='<p><b>时间：</b>'+esc(json.dumps(node['decision_time'],ensure_ascii=False))+'</p>'
        node_html+='<p><b>指南：</b>'+esc(', '.join(node['guideline_ids']))+'</p><p><b>证据缺口：</b>'+esc('；'.join(node['gaps']))+'</p>'
        node_html+='<details><summary>完整结构化节点、来源定位和独立复核</summary><pre>'+esc(json.dumps(node,ensure_ascii=False,indent=2))+'</pre></details></article>'
    trace=''
    for i,call in enumerate(calls,1):
        trace+='<details><summary>'+esc(f"#{i} {call['case_id']} · {call['tool']} · {'失败' if call['is_error'] else '成功'}")+'</summary><h3>实际参数</h3><pre>'+esc(json.dumps(call['args'],ensure_ascii=False,indent=2))+'</pre><h3>实际返回</h3><pre>'+esc(json.dumps(call['result'],ensure_ascii=False,indent=2))+'</pre></details>'
    (OUT/'annotation-replay.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>真实标注agent回看</title><style>body{max-width:1100px;margin:auto;padding:24px;font:16px/1.6 system-ui}pre{white-space:pre-wrap;overflow-wrap:anywhere}summary{cursor:pointer;padding:12px;border-bottom:1px solid #ccc}</style><h1>真实标注agent工具回看</h1><p>按原日志顺序展示实际参数与返回；回顾性锚点只用于标注，不进入评测输入。模型原始输出及未知版本见运行manifest。</p>'+trace+'</html>')
    links=[('完整S11纵向轨迹','trajectories/S11/index.html'),('结构化轨迹','trajectories/S11/trajectory.json'),
           ('独立来源校验','trajectories/S11/check.json'),('标注agent输入与配置',f'annotation/{run}/manifest.json'),
           ('逐步展开实际工具调用','annotation-replay.html'),
           ('真实工具请求和返回',f'annotation/{run}/calls.jsonl'),('agent原始输出',f'annotation/{run}/output.json'),
           ('独立复核后的节点','decisions.json'),('交付代码版本',f'annotation/{run}/delivery-manifest.json')]
    trajectory_links=''.join(f'<li><a href="trajectories/{case}/index.html">{case}</a>：{t["encounters"]}次就诊，{t["clinical_events"]}条临床事件，{t["source_rows"]}来源行。</li>' for case,t in trajectories.items())
    body=f'<h1>真实EHR纵向轨迹与PE决策点</h1><p>阶段成果：Expected Progress。真实病例资料仅限授权环境。</p><h2>1. 真实轨迹</h2><p>输入覆盖{coverage["patients"]}位患者、{coverage["visits"]}次就诊、{coverage["source_tables"]}张来源表；本轮导出4条患者轨迹，主展示S11。完整指提供的数据包内。</p><ul>'+trajectory_links+'</ul><h2>2. 历史相关决策点</h2><p>'+str(len(supported))+'个原文支持的不同就诊节点；实际检查不自动等于推荐检查。</p>'+node_html
    body+=f'<h2>3. 真实agent工作流</h2><p>运行 {esc(run)}，实际{receipt["calls"]}次工具调用，失败{receipt["failed_calls"]}次。角色为回顾性标注agent。</p><p>模型身份：{esc(manifest["model"])}。未公开精确版本，不作补写。</p>'
    body+='<h2>4. 产物与复现证据</h2><ul>'+''.join(f'<li><a href="{href}">{label}</a></li>' for label,href in links)+'</ul>'
    body+='<h2>5. 独立复核</h2><ul>'+''.join(f'<li><a href="reviews/{esc(name)}.json">{esc(name)}</a></li>' for name in reviews)+'</ul>'
    body+='<p><a href="reviews/final-audit.json">最终逐项验收记录</a>（最终封存时生成）。</p>'
    body+='<h2>6. 挑战与下一步</h2><ul>'+''.join('<li>'+esc(x)+'</li>' for x in summary['limitations'])+'</ul>'
    body+='<p>下一步：临床双人核验首单、证据与参考分支，冻结题集和指南；按患者划分，再开展四agent三条件配对比较、评分及失败分析。公开展示沿用合成病例。</p>'
    css='body{font:16px/1.7 -apple-system,BlinkMacSystemFont,"PingFang SC",sans-serif;max-width:1080px;margin:auto;padding:28px;color:#183134;background:#fafbf9}h1{font-size:28px}h2{margin-top:32px}article{border-top:1px solid #ccd4d3;padding:16px 0}p,li,small{overflow-wrap:anywhere}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:14px/1.6 monospace}summary{cursor:pointer;padding:8px}blockquote{margin:12px 0;padding-left:16px;border-left:2px solid #ccd4d3}small{color:#536568}a{color:#005f68}@media(max-width:600px){body{padding:16px}}'
    (OUT/'index.html').write_text('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>EHR阶段成果</title><style>'+css+'</style><main>'+body+'</main></html>')
    for name in ('summary.json','index.html','annotation-replay.html'):
        (OUT/name).chmod(0o600)
    print(json.dumps(dict(trajectory='S11',supported_nodes=len(supported),actual_calls=receipt['calls'],independent_reviews=list(reviews)),ensure_ascii=False))

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('--run',required=True);build(p.parse_args().run)
