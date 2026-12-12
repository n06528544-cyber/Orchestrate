#!/usr/bin/env python3
"""Compare allocation sets to worked examples; does not use sample labels for planning."""
import csv,json,pathlib,subprocess,sys,tempfile
root=pathlib.Path(__file__).resolve().parents[2]
def rows(p):
 with open(p,encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
def allocation(row):
 return sorted((a['ad_variant_id'],a['scope']['scope_id'],float(a['allocation_usd'])) for a in json.loads(row['allocations_json']))
with tempfile.TemporaryDirectory() as temp:
 out=pathlib.Path(temp)/'out.csv';traces=pathlib.Path(temp)/'traces.jsonl'
 subprocess.run([sys.executable,str(root/'code/main.py'),'--requests',str(root/'dataset/sample_marketing_requests.csv'),'--output',str(out),'--traces',str(traces),'--usage-report',str(pathlib.Path(temp)/'usage.md')],check=True)
 actual=rows(out);expected={x['case_id']:x for x in rows(root/'dataset/sample_output.csv')}
 compared=[x for x in actual if x['case_id'] in expected];matched=sum(allocation(x)==allocation(expected[x['case_id']]) for x in compared)
 print(f'Exact allocation matches: {matched}/{len(compared)}; this does not assess rationale, tests, creatives, or scored accuracy.')
 if len(compared)!=len(actual):raise SystemExit('Sample case coverage mismatch')
