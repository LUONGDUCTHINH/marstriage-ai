const assert = require('node:assert/strict');
const {generateKeyPairSync, sign} = require('node:crypto');
const probe = require('./hold-probe.cjs');
const {privateKey,publicKey} = generateKeyPairSync('rsa',{modulusLength:2048});
const jwk = {...publicKey.export({format:'jwk'}),kid:'fixture',alg:'RS256',use:'sig'};
const cfg = {issuer:'https://cognito-idp.ap-southeast-2.amazonaws.com/ap-southeast-2_mock',
 clientId:'mock',apiOrigin:'https://mock.execute-api.ap-southeast-2.amazonaws.com',approvedJob:'a'.repeat(32),keys:[jwk]};
const now = Math.floor(Date.now()/1000);
const enc = v => Buffer.from(JSON.stringify(v)).toString('base64url');
function issue(changes={},header={}) {
 const raw = enc({alg:'RS256',kid:'fixture',...header})+'.'+enc({iss:cfg.issuer,client_id:'mock',token_use:'access',
  scope:'marstriage-api/jobs.access',iat:now,exp:now+600,...changes});
 return raw+'.'+sign('RSA-SHA256',Buffer.from(raw),privateKey).toString('base64url');
}
(async()=>{
 let calls = 0;
 const jwt = issue();
 const send = async (url,options) => {
  calls++;
  assert.equal(url,cfg.apiOrigin+'/web/jobs/'+cfg.approvedJob);
  assert.equal(options.method,'GET');
  assert.equal(options.redirect,'error');
  assert.equal(options.credentials,'omit');
  assert.ok(options.headers.Authorization === 'Bearer '+jwt);
  return Response.json({message:'HOLD'},{status:503});
 };
 const bad = [{iss:'other'},{client_id:'other'},{token_use:'id'},{scope:''},{exp:now-1},{iat:now+900},{nbf:now+600},{aud:'wrong'}].map(x=>issue(x));
 bad.push(issue({},{kid:'wrong'}),issue({},{alg:'none'}),'malformed',jwt.replace(/(\.[^.]+\.)(.)/, (_, prefix, ch) => prefix + (ch === 'A' ? 'B' : 'A')));
 for (const token of bad) await assert.rejects(probe(cfg,send)(token));
 assert.equal(calls,0);
 const once = probe(cfg,send);
 const first = once(jwt);
 await assert.rejects(once(jwt));
 assert.equal(await first,'HOLD');
 assert.equal(calls,1);
 for (const status of [401,403,429,500,502,503,200]) {
  await assert.rejects(probe(cfg,async()=>Response.json({message:'Unavailable'},{status}))(jwt));
 }
 let attempts=0;
 const timeout=probe(cfg,async()=>{attempts++;throw Error('timeout')});
 await assert.rejects(timeout(jwt));
 await assert.rejects(timeout(jwt));
 assert.equal(attempts,1);
 assert.throws(()=>probe({...cfg,apiOrigin:'https://example.invalid'},send));
 console.log('PASS offline RS256, 12 invalid tokens, pinned GET, concurrent reuse, 7 unexpected responses, timeout and origin');
})().catch(()=>{console.error('Offline probe test failed');process.exitCode=1});
