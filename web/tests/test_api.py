import io,json,sys,threading,unittest,urllib.request,urllib.error
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import server
class APITest(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.http=server.ThreadingHTTPServer(('127.0.0.1',0),server.Handler);cls.port=cls.http.server_port
  cls.thread=threading.Thread(target=cls.http.serve_forever,daemon=True);cls.thread.start()
 @classmethod
 def tearDownClass(cls):cls.http.shutdown();cls.http.server_close();cls.thread.join()
 def setUp(self):
  self.patches=[patch.object(server,'AI_ENABLED',True),patch.object(server,'ACCESS_CODE','unit-test-code'),patch.object(server,'GROQ_KEY','unit-test-key')]
  for p in self.patches:p.start()
  server.SESSIONS.clear();server.LOGIN_ATTEMPTS.clear()
 def tearDown(self):
  for p in self.patches:p.stop()
 def post(self,path,data,cookie=None,origin=True):
  url=f'http://127.0.0.1:{self.port}'+path
  headers={'Content-Type':'application/json','X-Pacer-Request':'1'}
  if origin:headers['Origin']=f'http://127.0.0.1:{self.port}'
  if cookie:headers['Cookie']=cookie
  req=urllib.request.Request(url,data=json.dumps(data).encode(),headers=headers,method='POST')
  try:
   with urllib.request.urlopen(req,timeout=5) as r:return r.status,dict(r.headers),json.load(r)
  except urllib.error.HTTPError as e:return e.code,dict(e.headers),json.load(e)
 def login(self):
  status,headers,_=self.post('/api/login',{'access_code':'unit-test-code'});self.assertEqual(status,200)
  return headers['Set-Cookie'].split(';')[0]
 def test_requires_origin_and_auth(self):
  self.assertEqual(self.post('/api/login',{'access_code':'unit-test-code'},origin=False)[0],403)
  self.assertEqual(self.post('/api/chat',{'messages':[{'role':'user','content':'hello'}]})[0],401)
 def test_wrong_password(self):self.assertEqual(self.post('/api/login',{'access_code':'wrong'})[0],401)
 def test_live_chat_mocked(self):
  cookie=self.login();payload={'choices':[{'message':{'content':'Hello from test'}}]}
  class Response(io.BytesIO):
   headers={}
   def __enter__(self):return self
   def __exit__(self,*args):self.close()
  # Patch only the server's HTTP method; test client uses a saved original.
  original=urllib.request.urlopen
  def fake(req,*args,**kwargs):
   if getattr(req,'full_url','').startswith('https://api.groq.com/'):
    body=json.loads(req.data);self.assertEqual(body['messages'][-1]['content'],'Explain case_36');self.assertIn('case_36',body['messages'][1]['content'])
    return Response(json.dumps(payload).encode())
   return original(req,*args,**kwargs)
  with patch.object(server.http_request,'urlopen',side_effect=fake):
   status,_,out=self.post('/api/chat',{'messages':[{'role':'user','content':'Explain case_36'}]},cookie)
  self.assertEqual(status,200);self.assertEqual(out['answer'],'Hello from test');self.assertNotIn('unit-test-key',json.dumps(out))
 def test_bad_upstream_is_sanitized(self):
  cookie=self.login();original=urllib.request.urlopen
  def fake(req,*a,**k):
   if getattr(req,'full_url','').startswith('https://api.groq.com/'):raise urllib.error.URLError('secret upstream error')
   return original(req,*a,**k)
  with patch.object(server.http_request,'urlopen',side_effect=fake):status,_,out=self.post('/api/chat',{'messages':[{'role':'user','content':'hi'}]},cookie)
  self.assertEqual(status,502);self.assertNotIn('secret',json.dumps(out))
if __name__=='__main__':unittest.main()
