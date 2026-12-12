#!/usr/bin/env python3
"""Independent structural / arithmetic audit with explicit manual-review flags."""
import argparse,csv,json,pathlib,sqlite3,collections,math
R=pathlib.Path(__file__).resolve().parents[2]
FIELDS=['case_id','allocations_json','unallocated_budget_usd','decision_metrics_json','creative_recommendations_json','comparisons_json','evidence_refs_json','rationale']
def records(path):
 with path.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def main():
 p=argparse.ArgumentParser();p.add_argument('--data',type=pathlib.Path,default=R/'dataset');p.add_argument('--output',type=pathlib.Path,default=R/'output.csv');p.add_argument('--report',type=pathlib.Path,default=R/'code/evaluation/evaluation.md');args=p.parse_args()
 reqs=records(args.data/'marketing_requests.csv');outs=records(args.output);req={r['case_id']:r for r in reqs}; errors=[]
 if not outs or list(outs[0])!=FIELDS: errors.append('Incorrect output header')
 ids=[r['case_id'] for r in outs]
 if len(ids)!=len(set(ids)) or set(ids)!=set(req):errors.append('Case coverage or uniqueness mismatch')
 def db(n):
  c=sqlite3.connect(args.data/(n+'.sqlite'));c.row_factory=sqlite3.Row;return c
 scopes=db('case_scopes');limits=db('ad_limits');deliveries=db('delivery_report');outcomes=db('outcome_reports');secondary=db('secondary_reports');ads=db('ads');ab=db('ab_tests');segments=db('video_segment_metrics')
 source_maps={}
 for conn,table,key in [(scopes,'case_scopes','scope_id'),(limits,'ad_limits','limit_id'),(deliveries,'delivery_report','delivery_id'),(outcomes,'outcome_reports','report_id'),(secondary,'secondary_reports','report_id'),(ads,'ads','ad_id'),(ab,'ab_tests','comparison_id'),(segments,'video_segment_metrics','segment_report_id')]:
  for rec in conn.execute('select * from '+table):source_maps.setdefault(rec[key],[]).append((table,dict(rec)))
 def source_ok(source,cid,cutoff,campaign):
  if source==cid:return True
  if source.startswith('campaign_briefs/'):
   p=(args.data/source).resolve()
   return (args.data/'campaign_briefs').resolve() in p.parents and p.is_file() and ('`'+campaign+'`') in p.read_text(encoding='utf-8')
  for table,record in source_maps.get(source,[]):
   date=record.get('reported_on') or record.get('delivery_date')
   if date and date>cutoff:continue
   if table=='case_scopes' and record['case_id']!=cid:continue
   if table=='ads' and record['campaign_id']!=campaign:continue
   if table=='ad_limits' and (record['effective_on']>cutoff or not scopes.execute('select 1 from case_scopes where scope_id=? and case_id=?',(record['scope_id'],cid)).fetchone()):continue
   if table in ('delivery_report','outcome_reports','secondary_reports','video_segment_metrics','ab_tests'):
    d=record if table=='delivery_report' else deliveries.execute('select * from delivery_report where delivery_id=?',(record['delivery_id'],)).fetchone()
    if not d or d['delivery_date']>cutoff or not scopes.execute('select 1 from case_scopes where scope_id=? and case_id=?',(d['scope_id'],cid)).fetchone():continue
   return True
  return False
 totals=collections.Counter();lines=[]
 for row in outs:
  cid=row['case_id'];r=req.get(cid);fail=[];warn=[]
  if not r:continue
  try:
   js={k:json.loads(row[k]) for k in FIELDS if k.endswith('_json')}
   if not all(isinstance(v,list) and all(isinstance(o,dict) for o in v) for v in js.values()): raise ValueError('JSON fields must be arrays of objects')
   alloc=js['allocations_json']; metrics=js['decision_metrics_json'];refs=js['evidence_refs_json']; budget=float(r['budget_usd']);left=float(row['unallocated_budget_usd'])
   for ref in refs:
    source=ref.get('source_id','')
    if not source_ok(source,cid,r['as_of'],r['campaign_id']):fail.append('unknown, out-of-scope or future reference: '+str(source))
   if left < -0.001 or abs(sum(float(a['allocation_usd']) for a in alloc)+left-budget)>.011:fail.append('budget does not reconcile')
   mm={(m['scope']['scope_id'],m['ad_variant_id']):m for m in metrics};by_scope=collections.defaultdict(float)
   for a in alloc:
    sid=a['scope']['scope_id'];ad=a['ad_variant_id'];amount=float(a['allocation_usd']);by_scope[sid]+=amount
    s=scopes.execute('select * from case_scopes where scope_id=? and case_id=?',(sid,cid)).fetchone()
    if not s or not s['eligible'] or amount<=0:fail.append('ineligible scope or nonpositive allocation');continue
    cap=limits.execute('select * from ad_limits where scope_id=? and ad_id=? and effective_on<=? and reported_on<=? order by effective_on desc,reported_on desc limit 1',(sid,ad,r['as_of'],r['as_of'])).fetchone()
    if cap and cap['max_spend_usd'] is not None and amount>cap['max_spend_usd']+.001:fail.append('ad cap exceeded')
    m=mm.get((sid,ad))
    if not m or m['primary']['status']!='confirmed' or m['secondary']['status']!='confirmed' or m['secondary']['meets_limit'] is not True:fail.append('funded placement lacks confirmed passing metrics');continue
    ds=deliveries.execute('select * from delivery_report where scope_id=? and ad_id=? and delivery_date<=?',(sid,ad,r['as_of'])).fetchall()
    if not ds:fail.append('missing delivery');continue
    os=[];ss=[]
    for d in ds:
     o=outcomes.execute('select * from outcome_reports where delivery_id=? and event=? and reported_on<=? order by reported_on desc,report_id desc limit 1',(d['delivery_id'],r['success_event'],r['as_of'])).fetchone()
     q=secondary.execute('select * from secondary_reports where delivery_id=? and metric=? and reported_on<=? order by reported_on desc,report_id desc limit 1',(d['delivery_id'],r['secondary_metric'],r['as_of'])).fetchone()
     if not o or o['count'] is None or not q or q['numerator'] is None or not q['denominator']:fail.append('missing or pending underlying report');break
     os.append(o);ss.append(q)
     refids={x['source_id'] for x in refs}
     if not {d['delivery_id'],o['report_id'],q['report_id']}<=refids:fail.append('missing source reference')
    else:
     n=sum(x['numerator'] for x in ss);den=sum(x['denominator'] for x in ss);rate=100*n/den;limit=float(r['secondary_limit_pct']);op=r['secondary_operator'];ok={'<=':rate<=limit,'<':rate<limit,'>=':rate>=limit,'>':rate>limit}.get(op,False)
     if not ok or abs(m['secondary']['value']-rate)>.001:fail.append('secondary arithmetic or limit failure')
     count=sum(x['count'] for x in os);spend=sum(x['spend_usd'] for x in ds)
     if m['primary']['qualifying_outcomes']!=count or abs(m['primary']['spend_usd']-spend)>.011:fail.append('primary underlying count or spend mismatch')
     if r['objective']=='cost_per_outcome' and count and abs(m['primary']['value']-spend/count)>.001:fail.append('cost-per-outcome arithmetic failure')
   for sid,v in by_scope.items():
    cap=scopes.execute('select max_spend_usd from case_scopes where scope_id=?',(sid,)).fetchone()[0]
    if cap is not None and v>cap+.001:fail.append('scope cap exceeded')
   if not any(str(x.get('source_id','')).startswith('campaign_briefs/') for x in refs):fail.append('brief missing')
   for c in js['creative_recommendations_json']:
    ad=c.get('ad_variant_id');reference=c.get('reference')
    a=ads.execute('select * from ads where ad_id=? and campaign_id=?',(ad,r['campaign_id'])).fetchone() if ad else None
    if ad and not a: fail.append('creative ad absent from campaign catalog')
    if reference and a and reference not in ((a['ad_copy'] or '')+' CTA: '+(a['cta'] or 'not recorded')):
     warn.append('creative reference is not a directly verified copy quotation; check visual/timestamp evidence')
   for comparison in js['comparisons_json']:
    if comparison.get('status')=='analyzed':
     tid=comparison.get('comparison_id')
     if not source_ok(str(tid),cid,r['as_of'],r['campaign_id']):fail.append('invalid completed comparison reference')
     for arm in comparison.get('arm_results',[]):
      for did in arm.get('delivery_ids',[]):
       if not ab.execute('select 1 from ab_tests where comparison_id=? and arm_id=? and delivery_id=? and reported_on<=?',(tid,arm.get('arm_id'),did,r['as_of'])).fetchone():fail.append('comparison arm assignment not supported')
      if arm.get('status')=='confirmed':
       ods=[];sds=[];ds=[]
       for did in arm.get('delivery_ids',[]):
        ds.append(deliveries.execute('select * from delivery_report where delivery_id=?',(did,)).fetchone())
        ods.append(outcomes.execute('select * from outcome_reports where delivery_id=? and event=? and reported_on<=? order by reported_on desc,report_id desc limit 1',(did,r['success_event'],r['as_of'])).fetchone())
        sds.append(secondary.execute('select * from secondary_reports where delivery_id=? and metric=? and reported_on<=? order by reported_on desc,report_id desc limit 1',(did,r['secondary_metric'],r['as_of'])).fetchone())
       if not ds or any(x is None for x in ds+ods+sds) or any(x['count'] is None for x in ods) or any(x['numerator'] is None or not x['denominator'] for x in sds):fail.append('comparison confirmed without supporting records')
       elif arm.get('outcomes')!=sum(x['count'] for x in ods) or arm.get('secondary_numerator')!=sum(x['numerator'] for x in sds) or arm.get('secondary_denominator')!=sum(x['denominator'] for x in sds) or abs(arm.get('spend_usd')-sum(x['spend_usd'] for x in ds))>.011:fail.append('comparison arm counts do not match underlying records')
    elif comparison.get('status')=='proposed':warn.append('proposed test design, cost and timing require review')
   if not js['comparisons_json']:warn.append('no comparison; check whether request needs one')
   warn.append('manual review needed for question-specific constraints, creative interpretation, causal validity, test feasibility and global optimality')
   if r['objective']=='net_value':warn.append('verify contribution terms and value calculations')
  except (ValueError,KeyError,TypeError,ZeroDivisionError) as e:fail.append('malformed plan: '+str(e))
  verdict='FAIL' if fail else 'REVIEW';totals[verdict]+=1
  lines.append(f"- **{cid}: {verdict}** — "+('; '.join(dict.fromkeys(fail+warn))))
 # Generate the sample predictions independently of this scored run.
 import subprocess,sys,tempfile
 with tempfile.TemporaryDirectory() as tmp:
  sample=pathlib.Path(tmp)/'sample.csv';trace=pathlib.Path(tmp)/'trace.jsonl';usage=pathlib.Path(tmp)/'usage.md'
  subprocess.run([sys.executable,str(R/'code/main.py'),'--data',str(args.data),'--requests',str(args.data/'sample_marketing_requests.csv'),'--output',str(sample),'--traces',str(trace),'--usage-report',str(usage)],check=True,stdout=subprocess.DEVNULL)
  sample_rows=records(sample);expected={r['case_id']:r for r in records(args.data/'sample_output.csv')}
  def allocation(row):return sorted((x['ad_variant_id'],x['scope']['scope_id'],float(x['allocation_usd'])) for x in json.loads(row['allocations_json']))
  sample_matches=sum(1 for x in sample_rows if x['case_id'] in expected and allocation(x)==allocation(expected[x['case_id']]))
 report=['# Evaluation report','',f"Audited {len(outs)} output rows against {len(reqs)} requests. Structural/arithmetic failures: {totals['FAIL']}; manual-review cases: {totals['REVIEW']}. No case is marked PASS because creative evidence and request-specific reasoning were not comprehensively verified.",'', 'Checks: schema and coverage, reconciliation, scope and ad caps, funded metric status, report cutoffs, references, and independently recomputed outcome counts and secondary rates. Unfunded candidates, ad campaign membership, report windows, optimality, language, comparisons and visual claims are not exhaustively audited. Comparison arm assignments, source existence and confirmed arm counts are checked, but semantic creative content and all comparison conclusions are not fully validated. No external judge or ground-truth quality score is implied.', '', 'Sample allocation comparison (baseline): '+str(sample_matches)+'/'+str(len(sample_rows))+' exact matches; does not assess reasoning, creative, or scored quality.', '', 'Global errors: '+('; '.join(errors) if errors else 'none'),'', '## Per-case verdicts','']+lines
 args.report.parent.mkdir(parents=True,exist_ok=True);args.report.write_text('\n'.join(report)+'\n',encoding='utf-8');print('\n'.join(report[:6]));return 1 if errors or totals['FAIL'] else 0
if __name__=='__main__':raise SystemExit(main())
