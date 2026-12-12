import csv, json, pathlib, sys, unittest
ROOT=pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/'code'))
import main

@unittest.skipUnless((ROOT/'dataset/marketing_requests.csv').exists(),'requires starter dataset')
class PlannerTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.db=main.load(ROOT/'dataset')
  with (ROOT/'dataset/sample_marketing_requests.csv').open() as f: cls.requests=list(csv.DictReader(f))
 def test_budget_and_eligible(self):
  for r in self.requests:
   p,_=main.make_plan(self.db,ROOT/'dataset',r)
   self.assertAlmostEqual(sum(x['allocation_usd'] for x in p['allocations_json'])+p['unallocated_budget_usd'],float(r['budget_usd']),places=2)
   self.assertTrue(all(next(m for m in p['decision_metrics_json'] if m['ad_variant_id']==a['ad_variant_id'] and m['scope']==a['scope'])['secondary']['meets_limit'] for a in p['allocations_json']))
 def test_no_future_snapshots(self):
  for r in self.requests:
   _,t=main.make_plan(self.db,ROOT/'dataset',r)
   for item in t['evidence']:
    for delivery,outcome,secondary in item['deliveries']:
     self.assertLessEqual(delivery['delivery_date'],r['as_of'])
     for report in (outcome,secondary):
      if report:self.assertLessEqual(report['reported_on'],r['as_of'])
 def test_zero_budget(self):
  r=dict(self.requests[0],budget_usd='0');p,_=main.make_plan(self.db,ROOT/'dataset',r)
  self.assertEqual(p['allocations_json'],[]);self.assertEqual(p['unallocated_budget_usd'],0)
if __name__=='__main__':unittest.main()
