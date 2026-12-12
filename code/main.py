#!/usr/bin/env python3
"""Evidence-first campaign planner. See README for conservative assumptions."""
import argparse, csv, json, sqlite3, pathlib, re, hashlib, random
from collections import defaultdict

ROOT = pathlib.Path(__file__).resolve().parent.parent
FIELDS = ['case_id','allocations_json','unallocated_budget_usd','decision_metrics_json','creative_recommendations_json','comparisons_json','evidence_refs_json','rationale']

def dumps(x): return json.dumps(x, ensure_ascii=False, separators=(',',':'), allow_nan=False)

def load(data):
    db = sqlite3.connect(':memory:'); db.row_factory = sqlite3.Row
    for name in ['ads','case_scopes','delivery_report','outcome_reports','secondary_reports','ad_limits','ab_tests','video_segment_metrics']:
        db.execute('ATTACH DATABASE ? AS '+name, (str(data/(name+'.sqlite')),))
    return db

def rows(db, sql, args=()): return [dict(x) for x in db.execute(sql,args)]

def latest(db, table, delivery, key, value, cutoff):
    return next(iter(rows(db, f'SELECT * FROM {table}.{table} WHERE delivery_id=? AND {key}=? AND reported_on<=? ORDER BY reported_on DESC, report_id DESC LIMIT 1', (delivery,value,cutoff))),None)

def read_brief(data, campaign):
    for p in sorted((data/'campaign_briefs').glob('*.md')):
        text=p.read_text(encoding='utf-8')
        if f'`{campaign}`' in text: return p.name,text
    return None,''

def inspect_media(data, path):
    """Read actual local asset, but do not claim to visually understand its contents."""
    if not path: return None
    p=(data/path).resolve()
    if data.resolve() not in p.parents or not p.is_file(): return {'path':path,'available':False}
    b=p.read_bytes()
    return {'path':path,'available':True,'bytes':len(b),'sha256':hashlib.sha256(b).hexdigest()}

def terms(req, ad):
    # Explicit per-ad signed contribution terms override general unit values.
    text=req['question']
    matches=re.findall(r'\$([\d,.]+)\s+per\s+(?:qualifying\s+)?unit\s+for\s+(ad_\d+)',text,re.I)
    lookup={a:float(v.replace(',','')) for v,a in matches}
    if req['objective']=='net_value' and re.search(r'contribution',text,re.I):
        lookup.update({a:float(v.replace(',','')) for v,a in re.findall(r'\$([\d,.]+)\s+for\s+(ad_\d+)',text,re.I)})
    if ad in lookup: return lookup[ad]
    if req['outcome_value_usd']:
        return float(req['outcome_value_usd'])-float(req['incentive_cost_usd'] or 0)
    return None

def make_plan(db,data,req):
    cutoff=req['as_of']; case=req['case_id']; lim=float(req['secondary_limit_pct']); budget=float(req['budget_usd']); op=req['secondary_operator']
    briefname,brief=read_brief(data,req['campaign_id'])
    scopes=rows(db,'SELECT * FROM case_scopes.case_scopes WHERE case_id=? ORDER BY scope_id',(case,))
    refs=[{'source_id':case,'detail':'Request, objective, budget, cutoff and secondary limit.'}]
    if briefname: refs.append({'source_id':'campaign_briefs/'+briefname,'detail':'Campaign brief and qualifying event.'})
    metrics=[]; candidates=[]; evidence=[]; delivery_metrics={}; assets={}
    for s in scopes:
        refs.append({'source_id':s['scope_id'],'detail':f"Eligibility={s['eligible']}; cap={s['max_spend_usd']}; {s['region']}, {s['audience']}, {s['channel']}, language={s['language']}."})
        deliveries=rows(db,'''SELECT d.*, a.ad_copy,a.cta,a.media_path,a.ad_source,a.campaign_id FROM delivery_report.delivery_report d JOIN ads.ads a ON d.ad_id=a.ad_id WHERE d.scope_id=? AND d.delivery_date<=? AND a.campaign_id=? AND a.ad_source='campaign' ORDER BY d.ad_id,d.delivery_id''',(s['scope_id'],cutoff,req['campaign_id']))
        groups=defaultdict(list)
        for d in deliveries: groups[d['ad_id']].append(d)
        for ad,ds in groups.items():
            observations=[]
            for d in ds:
                o=latest(db,'outcome_reports',d['delivery_id'],'event',req['success_event'],cutoff)
                sec=latest(db,'secondary_reports',d['delivery_id'],'metric',req['secondary_metric'],cutoff)
                segments=rows(db,'SELECT * FROM video_segment_metrics.video_segment_metrics WHERE delivery_id=? AND reported_on<=? ORDER BY segment_start_ms',(d['delivery_id'],cutoff))
                delivery_metrics[d['delivery_id']]={'delivery':d,'outcome':o,'secondary':sec,'segments':segments}
                for seg in segments:
                    refs.append({'source_id':seg['segment_report_id'],'detail':f"Video segment {seg['segment_start_ms']}–{seg['segment_end_ms']} ms: {seg['playbacks_at_end']}/{seg['playbacks_at_start']} retained, {seg['cta_clicks']} CTA clicks. Engagement is not a qualifying outcome."})
                refs.append({'source_id':d['delivery_id'],'detail':f"{ad}; spend ${d['spend_usd']}; {d['impressions']} impressions, {d['clicks']} clicks."})
                if o: refs.append({'source_id':o['report_id'],'detail':f"{o['event']}: {o['count']}; reported {o['reported_on']}; settles {o['settles_on']}."})
                if sec: refs.append({'source_id':sec['report_id'],'detail':f"{sec['metric']}: {sec['numerator']}/{sec['denominator']}; reported {sec['reported_on']}; settles {sec['settles_on']}."})
                observations.append((d,o,sec))
            # Never mix a known cohort with a missing or pending cohort.
            o_ok=all(o and o['count'] is not None and o['stage']=='outcome' for _,o,_ in observations)
            s_ok=all(q and q['numerator'] is not None and q['denominator'] is not None and q['denominator']>0 for _,_,q in observations)
            count=sum(o['count'] for _,o,_ in observations) if o_ok else None
            spend=sum(d['spend_usd'] for d,_,_ in observations)
            num=sum(q['numerator'] for _,_,q in observations) if s_ok else None
            den=sum(q['denominator'] for _,_,q in observations) if s_ok else None
            rate=100*num/den if den else None
            passes=({'<=':lambda x:x<=lim,'<':lambda x:x<lim,'>=':lambda x:x>=lim,'>':lambda x:x>lim}.get(op,lambda x:False)(rate) if rate is not None else None)
            cost=spend/count if count else None
            primary_status='confirmed' if o_ok else ('pending' if any(o and o['count'] is None for _,o,_ in observations) else 'unavailable')
            secondary_status='confirmed' if s_ok else ('pending' if any(q and q['numerator'] is None for _,_,q in observations) else 'unavailable')
            unitvalue=terms(req,ad)
            score=(unitvalue*count/spend-1 if unitvalue is not None and spend and count is not None else None) if req['objective']=='net_value' else (count/spend if count is not None and spend else None)
            primary_value=cost if req['objective']=='cost_per_outcome' else (score if req['objective']=='net_value' else count)
            m={'ad_variant_id':ad,'scope':{'scope_id':s['scope_id']},'primary':{'name':req['objective'],'value':round(primary_value,4) if primary_value is not None else None,'unit':'USD per outcome' if req['objective']=='cost_per_outcome' else ('net USD per USD spent' if req['objective']=='net_value' else 'outcomes'),'status':primary_status if primary_value is not None else ('pending' if primary_status=='pending' else 'unavailable'), 'spend_usd':round(spend,2),'qualifying_outcomes':count},'secondary':{'name':req['secondary_metric'],'value':round(rate,4) if rate is not None else None,'unit':'percent','status':secondary_status,'operator':op,'limit':lim,'meets_limit':passes,'numerator':num,'denominator':den}}
            if count is not None and spend>0:
                # Gamma-Poisson posterior, descriptive only; it does not certify safety.
                rng=random.Random(int.from_bytes(hashlib.sha256((case+'|'+s['scope_id']+'|'+ad).encode()).digest()[:8],'big'))
                draws=sorted(rng.gammavariate(count+0.5,1.0/spend) for _ in range(1000))
                m['primary']['outcomes_per_usd_95pct_posterior_interval']=[round(draws[25],5),round(draws[974],5)]
                m['primary']['interval_assumption']='Poisson outcomes, Jeffreys prior; ignores confounding and future drift'
            if unitvalue is not None: m['primary']['contribution_per_outcome_usd']=unitvalue
            metrics.append(m)
            limits=rows(db,'SELECT * FROM ad_limits.ad_limits WHERE scope_id=? AND ad_id=? AND reported_on<=? AND effective_on<=? ORDER BY effective_on DESC, reported_on DESC',(s['scope_id'],ad,cutoff,cutoff))
            # The most recent effective row is the applicable limit, not historical minima.
            cap=limits[0]['max_spend_usd'] if limits else None
            if limits: refs.append({'source_id':limits[0]['limit_id'],'detail':f"Effective ad spend cap ${cap}; remaining capacity {limits[0]['remaining_capacity']}."})
            if s['eligible'] and passes and score is not None and count and (req['objective']!='net_value' or score>0): candidates.append({'scope':s,'ad':ad,'score':score,'cap':cap,'metric':m,'asset':ds[0]})
            assets[ad]=inspect_media(data,ds[0]['media_path'])
            refs.append({'source_id':ad,'detail':f"Catalog ad copy, CTA and media path: {ds[0]['media_path']}."})
            evidence.append({'scope':s,'ad':ad,'deliveries':observations,'video_segments':[seg for d in ds for seg in delivery_metrics[d['delivery_id']]['segments']],'metric':m,'limits':limits,'creative':{k:ds[0][k] for k in ['ad_copy','cta','media_path']},'media_inspection':assets[ad]})
    candidates.sort(key=lambda x:(-x['score'],x['scope']['scope_id'],x['ad']))
    left=budget; used=defaultdict(float); allocations=[]
    for c in candidates:
        sc=c['scope']; room=(sc['max_spend_usd'] if sc['max_spend_usd'] is not None else budget)-used[sc['scope_id']]
        amount=round(max(0,min(left,room,c['cap'] if c['cap'] is not None else budget)),2)
        if amount>0:
            allocations.append({'ad_variant_id':c['ad'],'scope':{'scope_id':sc['scope_id']},'allocation_usd':amount}); used[sc['scope_id']]+=amount;left=round(left-amount,2)
    creative=[]
    for a in allocations:
        ad=a['ad_variant_id']; asset=next(c['asset'] for c in candidates if c['ad']==ad and c['scope']['scope_id']==a['scope']['scope_id'])
        creative.append({'ad_variant_id':ad,'element':'copy and CTA','proposed_change':'Keep the observed creative for rollout; test changes separately before scaling.','reference':f"{asset['ad_copy'] or ''} CTA: {asset['cta'] or 'not recorded'}"})
        refs.append({'source_id':ad,'detail':f"Catalog copy, CTA and media path {asset['media_path']}; local file inspection: {assets[ad]}."})
    comparisons=[]
    tests=rows(db,'''SELECT t.* FROM ab_tests.ab_tests t JOIN delivery_report.delivery_report d ON d.delivery_id=t.delivery_id JOIN case_scopes.case_scopes s ON s.scope_id=d.scope_id WHERE s.case_id=? AND t.reported_on<=? ORDER BY t.comparison_id,t.arm_id''',(case,cutoff))
    bytest=defaultdict(list)
    for t in tests: bytest[t['comparison_id']].append(t)
    for tid,ts in bytest.items():
        arms=defaultdict(list)
        for t in ts: arms[t['arm_id']].append(t['delivery_id'])
        results=[]
        for arm,ids in arms.items():
            dm=[delivery_metrics.get(i) for i in ids]; valid=all(dm)
            oo=valid and all(x['outcome'] and x['outcome']['count'] is not None for x in dm)
            ss=valid and all(x['secondary'] and x['secondary']['numerator'] is not None and x['secondary']['denominator'] for x in dm)
            spend=sum(x['delivery']['spend_usd'] for x in dm) if valid else None
            count=sum(x['outcome']['count'] for x in dm) if oo else None
            n=sum(x['secondary']['numerator'] for x in dm) if ss else None; den=sum(x['secondary']['denominator'] for x in dm) if ss else None
            results.append({'arm_id':arm,'delivery_ids':ids,'spend_usd':spend,'outcomes':count,'cost_per_outcome':round(spend/count,4) if count else None,'secondary_numerator':n,'secondary_denominator':den,'secondary_pct':round(100*n/den,4) if den else None,'status':'confirmed' if oo and ss else 'pending or unavailable'})
        comparisons.append({'status':'analyzed','comparison_id':tid,'arms':list(arms),'varied':list(dict.fromkeys(t['changed_element'] for t in ts)),'held_fixed':list(dict.fromkeys(t['held_fixed'] for t in ts)),'finding':'See arm-level counts and rates. Only the recorded change can be attributed to this comparison; pending or unavailable results do not support rollout.','arm_results':results})
        refs.append({'source_id':tid,'detail':'Recorded comparison design and arm assignments; arm outcomes and secondary counts shown in comparison.'})
    if re.search(r'\b(?:a/b|ab test|test|experiment)\b',req['question'],re.I) and allocations:
        a=allocations[0]
        comparisons.append({'status':'proposed','comparison_id':None,'arms':['current creative','one-element creative edit'],'varied':['one creative element chosen after reviewing the asset'],'held_fixed':['audience','placement','offer','measurement window','allocation per arm'], 'decision_rule':f"Switch only if the settled {req['success_event']} efficiency improves and {req['secondary_metric']} {op} {lim}% in the same eligible audience.",'available_for_test_usd':left,'estimated_cost_usd':None,'fits_budget':None,'feasibility_note':'Test prices, duration and reporting latency require explicit review; not included in rollout allocation.'})
    rationale=f"Rank eligible, confirmed, secondary-compliant deliveries by observed {'net contribution per dollar' if req['objective']=='net_value' else 'qualifying outcomes per dollar'}, subject to scope and ad caps. Historical averages are not guaranteed forecasts. ${left:.2f} remains unallocated; confirmed qualifying outcomes, a passing secondary review, or more eligible capacity could change the plan. Creative files were read but not visually interpreted."
    plan={'case_id':case,'allocations_json':allocations,'unallocated_budget_usd':left,'decision_metrics_json':metrics,'creative_recommendations_json':creative,'comparisons_json':comparisons,'evidence_refs_json':refs,'rationale':rationale}
    trace={'request':req,'brief_file':briefname,'brief':brief,'scopes':scopes,'evidence':evidence,'comparisons':tests,'allocation_policy':'historical outcome efficiency; confirmed-only; cap constrained','plan':plan}
    return plan,trace

def main():
    p=argparse.ArgumentParser();p.add_argument('--data',type=pathlib.Path,default=ROOT/'dataset');p.add_argument('--requests',type=pathlib.Path);p.add_argument('--output',type=pathlib.Path,default=ROOT/'output.csv');p.add_argument('--traces',type=pathlib.Path,default=ROOT/'code'/'traces.jsonl');p.add_argument('--planner',choices=['baseline','model'],default='baseline');p.add_argument('--vision',action='store_true',help='send local images to configured vision model');p.add_argument('--usage-report',type=pathlib.Path,default=ROOT/'code/evaluation/usage_report.md');a=p.parse_args()
    db=load(a.data); requests=list(csv.DictReader((a.requests or a.data/'marketing_requests.csv').open(encoding='utf-8-sig',newline='')))
    a.output.parent.mkdir(parents=True,exist_ok=True);a.traces.parent.mkdir(parents=True,exist_ok=True)
    from model_planner import ModelPlanner, write_usage
    planner=ModelPlanner(a.data,vision=a.vision) if a.planner=='model' else None
    with a.output.open('w',encoding='utf-8',newline='') as f,a.traces.open('w',encoding='utf-8') as t:
        w=csv.DictWriter(f,fieldnames=FIELDS,lineterminator='\n');w.writeheader()
        for req in requests:
            plan,trace=make_plan(db,a.data,req)
            if planner:
                plan,model_trace=planner.decide(req,plan,trace)
                trace['model']=model_trace
                trace['plan']=plan
            w.writerow({k:dumps(v) if k.endswith('_json') else v for k,v in plan.items()});t.write(dumps(trace)+'\n')
    write_usage(a.usage_report,planner,len(requests))
    print(f'Generated {len(requests)} plans in {a.output}; traces: {a.traces}')
if __name__=='__main__':main()
