import copy,csv,pathlib,sys,unittest,io,json,os
from unittest.mock import patch
R=pathlib.Path(__file__).resolve().parents[2];sys.path.insert(0,str(R/'code'))
import main,model_planner
@unittest.skipUnless((R/'dataset/sample_marketing_requests.csv').exists(),'requires starter data')
class GuardTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  with (R/'dataset/sample_marketing_requests.csv').open() as f:cls.req=next(csv.DictReader(f))
  cls.plan,cls.trace=main.make_plan(main.load(R/'dataset'),R/'dataset',cls.req)
 def valid(self):return {'allocations_json':copy.deepcopy(self.plan['allocations_json']),'creative_recommendations_json':[],'proposed_tests':[],'rationale':'Use supported placements.'}
 def test_valid_plan(self):
  result=model_planner.validate(self.req,self.plan,self.trace,self.valid())
  self.assertEqual(result['allocations_json'],self.plan['allocations_json'])
 def test_mock_model_round_trip(self):
  reply={'choices':[{'message':{'content':json.dumps(self.valid())}}],'usage':{'prompt_tokens':20,'completion_tokens':10}}
  class Response(io.BytesIO):
   def __enter__(self): return self
   def __exit__(self,*args): self.close()
  with patch.dict(os.environ,{'PLANNER_API_URL':'https://example.invalid/v1/chat/completions','PLANNER_MODEL':'test-model'}),patch('urllib.request.urlopen',return_value=Response(json.dumps(reply).encode())):
   planner=model_planner.ModelPlanner(R/'dataset');plan,trace=planner.decide(self.req,self.plan,self.trace)
  self.assertEqual(planner.calls,1);self.assertEqual(planner.input_tokens,20);self.assertEqual(planner.output_tokens,10)
  self.assertEqual(plan['allocations_json'],self.plan['allocations_json']);self.assertEqual(trace['model'],'test-model')
 def test_budget_rejected(self):
  x=self.valid();x['allocations_json'][0]['allocation_usd']=100000
  with self.assertRaises(ValueError):model_planner.validate(self.req,self.plan,self.trace,x)
 def test_unknown_id_rejected(self):
  x=self.valid();x['rationale']='Use delivery_99999999.'
  with self.assertRaises(ValueError):model_planner.validate(self.req,self.plan,self.trace,x)
 def test_unverifiable_copy_rejected(self):
  x=self.valid();x['creative_recommendations_json']=[{'ad_variant_id':x['allocations_json'][0]['ad_variant_id'],'element':'copy','proposed_change':'keep','reference':'fabricated line'}]
  with self.assertRaises(ValueError):model_planner.validate(self.req,self.plan,self.trace,x)
 def test_test_budget_computed_by_code(self):
  x=self.valid();x['proposed_tests']=[{'status':'proposed','comparison_id':None,'arms':['a','b'],'varied':['copy'],'held_fixed':['audience'],'decision_rule':'improve outcome','estimated_cost_usd':100000,'fits_budget':True}]
  result=model_planner.validate(self.req,self.plan,self.trace,x)
  self.assertFalse(result['comparisons_json'][-1]['fits_budget'])
if __name__=='__main__':unittest.main()
