const assert = require('assert');
process.env.GROQ_API_KEY = 'test-key';
process.env.PACER_ACCESS_CODE = 'test-code';
const handler = require('../api/index.js');
async function call(route, body, cookie) {
  const req = {method:'POST',query:{route},headers:{host:'pacer.test',origin:'https://pacer.test','x-pacer-request':'1',cookie:cookie||''},body};
  const res = {headers:{},setHeader(k,v){this.headers[k]=v},status(n){this.statusCode=n;return this},json(v){this.body=v;return this}};
  await handler(req,res); return res;
}
(async()=>{
  const login=await call('login',{access_code:'test-code'}); assert.equal(login.statusCode,200);
  const cookie=login.headers['Set-Cookie'].split(';')[0];
  global.fetch=async()=>({ok:true,json:async()=>({choices:[{message:{content:'Hello'}}]})});
  const publicChat=await call('chat',{messages:[{role:'user',content:'Hi'}]});
  assert.equal(publicChat.statusCode,200); assert.equal(publicChat.body.answer,'Hello');
  for (const [status,expected] of [[401,'API key'],[403,'permissions'],[429,'limit'],[400,'model'],[503,'temporarily'],[404,'HTTP 404'],[422,'HTTP 422']]) {
    global.fetch=async(_url, options)=>{assert.equal(JSON.parse(options.body).model,'openai/gpt-oss-120b');return {ok:false,status}};
    const response=await call('chat',{messages:[{role:'user',content:'Hello'}]},cookie);
    assert.equal(response.statusCode,502); assert(response.body.error.includes(expected));
    assert(!JSON.stringify(response.body).includes('test-key'));
  }
  global.fetch=async()=>{throw new Error('sensitive detail')};
  const failed=await call('chat',{messages:[{role:'user',content:'Hello'}]},cookie);
  assert.equal(failed.statusCode,502); assert(!JSON.stringify(failed.body).includes('sensitive detail'));
  console.log('Groq failure diagnostics tests passed');
})().catch(e=>{console.error(e);process.exitCode=1});
