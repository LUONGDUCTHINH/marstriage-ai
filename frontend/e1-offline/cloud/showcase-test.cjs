const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const {generateKeyPairSync,sign,createHash}=require('node:crypto');
const {privateKey,publicKey}=generateKeyPairSync('rsa',{modulusLength:2048});
const key={...publicKey.export({format:'jwk'}),alg:'RS256',use:'sig',kid:'test'};
const [html,csp]=JSON.parse(execFileSync('../../../.venv/bin/python',['-B','-c',
 'from showcase import render_demo;import json,sys;b,p=render_demo("http://127.0.0.1:52906",[json.load(sys.stdin)]);print(json.dumps([b.decode(),p]))'],
 {cwd:__dirname,input:JSON.stringify(key),maxBuffer:4000000}));
const cfg=JSON.parse(html.split('const settings=')[1].split(';\n')[0]);
const enc=x=>Buffer.from(JSON.stringify(x)).toString('base64url');
const now=Math.floor(Date.now()/1000);
const raw=enc({alg:'RS256',kid:'test'})+'.'+enc({iss:cfg.issuer,client_id:cfg.clientId,token_use:'access',scope:'marstriage-api/jobs.access',iat:now,exp:now+600});
const token=raw+'.'+sign('RSA-SHA256',Buffer.from(raw),privateKey).toString('base64url');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,args:['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND']});
 try{
 const page=await browser.newPage({serviceWorkers:'block'});
 page.setDefaultTimeout(5000);
 let unexpected=0,challenge;
 page.on('pageerror',e=>console.log(e.name,e.message.slice(0,78)));
 await page.route('**/*',async r=>{
  const u=new URL(r.request().url());
  if(u.origin===cfg.frontendOrigin && ['/','/auth/callback'].includes(u.pathname))return r.fulfill({body:html,headers:{'content-type':'text/html;charset=utf-8','content-security-policy':csp}});
  if(u.origin===cfg.issuerOrigin&&u.pathname==='/oauth2/authorize'){
   challenge=u.searchParams.get('code_challenge');
   return r.fulfill({status:302,headers:{location:cfg.frontendOrigin+'/auth/callback?code=fixture&state='+u.searchParams.get('state')}});
  }
  if(u.origin===cfg.issuerOrigin&&u.pathname==='/oauth2/token'){
   assert.equal(createHash('sha256').update(new URLSearchParams(r.request().postData()).get('code_verifier')).digest('base64url'),challenge);
   return r.fulfill({headers:{'access-control-allow-origin':cfg.frontendOrigin},json:{access_token:token,token_type:'Bearer',expires_in:600}});
  }
  unexpected++;return r.abort();
 });
 await page.goto(cfg.frontendOrigin);
 assert.equal(await page.locator('#tabs button').count(),5);
 for(const b of await page.locator('#tabs button').all()){
  await b.click();await page.locator('#result').evaluate(img=>img.decode());
 }
 for(const width of [390,1320]){
  await page.setViewportSize({width,height:900});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 }
 await page.click('#login');
 await page.click('#dry');
 await page.getByText(/Mô phỏng 503 HOLD thành công/).waitFor();
 assert.equal(unexpected,0);
 assert(await page.locator('#dry').isDisabled());
 assert(!await page.evaluate(()=>localStorage.length+sessionStorage.length));
 console.log('PASS desktop/mobile, 5 layers, PKCE, RS256, mock HOLD, no downstream requests');
 }finally{await browser.close()}
})().catch(e=>{console.error(e.message.slice(0,300));process.exitCode=1});
