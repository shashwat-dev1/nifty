import test from 'node:test';
import assert from 'node:assert/strict';
import {createHmac,scryptSync} from 'node:crypto';
import handler,{validSession} from '../web/api/gateway.mjs';
function response(){return {statusCode:200,headers:{},body:null,setHeader(k,v){this.headers[k]=v},status(v){this.statusCode=v;return this},json(v){this.body=v;return this},send(v){this.body=v;return this},end(){return this}}}
test('signed sessions expire and reject tampering',()=>{const key='x'.repeat(40),body='2000.nonce',sig=createHmac('sha256',key).update(body).digest('hex');assert(validSession(body+'.'+sig,key,1000));assert(!validSession(body+'.'+sig,key,2000));assert(!validSession(body+'.'+sig+'0',key,1000));});
test('login protects API, cookie expires, admin never forwards',async()=>{
 Object.assign(process.env,{BACKEND_ORIGIN:'https://example.onrender.com',BACKEND_API_KEY:'k'.repeat(40),DEMO_PASSWORD_VERIFIER:'salt:'+scryptSync('fixture-password','salt',32).toString('hex'),SESSION_SECRET:'s'.repeat(40)});
 let r=response();await handler({url:'/api/health',method:'GET',headers:{}},r);assert.equal(r.statusCode,401);
 r=response();await handler({url:'/api/cloud/login',method:'POST',headers:{host:'example.vercel.app',origin:'https://example.vercel.app'},body:{password:'wrong'}},r);assert.equal(r.statusCode,401);
 r=response();await handler({url:'/api/cloud/login',method:'POST',headers:{host:'example.vercel.app',origin:'https://example.vercel.app'},body:{password:'fixture-password'}},r);assert.equal(r.statusCode,200);assert(r.headers['Set-Cookie'].includes('Secure; HttpOnly; SameSite=Strict'));
 const cookie=r.headers['Set-Cookie'].split(';')[0];r=response();await handler({url:'/api/admin/jobs',method:'GET',headers:{cookie}},r);assert.equal(r.statusCode,403);
 const original=globalThis.fetch;
 try{
  globalThis.fetch=async(url,options)=>{assert.equal(String(url),'https://example.onrender.com/api/sbc/matches');assert.equal(options.method,'POST');return new Response(JSON.stringify({total:3}),{status:200,headers:{'Content-Type':'application/json'}})};
  r=response();await handler({url:'/api/sbc/matches',method:'POST',headers:{cookie,host:'example.vercel.app',origin:'https://example.vercel.app'},body:{grahas:['Sun']}},r);assert.equal(r.statusCode,200);
  r=response();await handler({url:'/api/sbc/matches',method:'POST',headers:{host:'example.vercel.app',origin:'https://example.vercel.app'},body:{}},r);assert.equal(r.statusCode,401);
  globalThis.fetch=async(url,options)=>{assert.equal(String(url),'https://example.onrender.com/api/market-day?day=2026-11-27');assert.equal(options.method,'GET');return new Response(JSON.stringify({day:'2026-11-27',rows:[]}),{status:200,headers:{'Content-Type':'application/json'}})};
  r=response();await handler({url:'/api/market-day?day=2026-11-27',method:'GET',headers:{cookie}},r);assert.equal(r.statusCode,200);
  r=response();await handler({url:'/api/market-day?day=2026-11-27',method:'GET',headers:{}},r);assert.equal(r.statusCode,401);
 }finally{globalThis.fetch=original}
});
