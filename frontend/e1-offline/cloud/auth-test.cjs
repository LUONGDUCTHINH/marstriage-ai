const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {execFileSync}=require('node:child_process');
const {createHash}=require('node:crypto');
const render=enabled=>JSON.parse(execFileSync('../../../.venv/bin/python',['-B','-c',
  'from auth_preview import render; import json; b,p=render('+ (enabled?'True':'False')+'); print(json.dumps([b.decode(),p]))'],{cwd:__dirname}));
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,args:['--disable-background-networking','--host-resolver-rules=MAP * ~NOTFOUND']});
 try{
  const ctx=await browser.newContext({serviceWorkers:'block'});
  const page=await ctx.newPage();
  page.setDefaultTimeout(5000);
  const app='http://localhost:5173',cb=app+'/auth/callback';
  const locked=render(false),auth=render(true);
  const cfg=JSON.parse(auth[0].match(/const settings=(\{[^;]+\});/)[1]);
  const login=cfg.issuerOrigin;
  assert(!auth[0].includes('apiOrigin')&&!auth[0].includes('approvedJob'));
  let enabled=false,bad=true,tokens=0,unexpected=0,challenge;
  await ctx.route('**/*',async route=>{
   const req=route.request(),u=new URL(req.url()),q=u.searchParams;
   if(u.origin===app && ['/','/auth/callback'].includes(u.pathname)){
    const [body,policy]=enabled?auth:locked;
    return route.fulfill({body,headers:{'content-security-policy':policy,'content-type':'text/html; charset=utf-8','referrer-policy':'no-referrer'}});
   }
   if(enabled && u.origin===login && u.pathname==='/oauth2/authorize'){
    assert.equal(q.get('client_id'),cfg.clientId);
    assert.equal(q.get('redirect_uri'),cb);
    assert.equal(q.get('scope'),'marstriage-api/jobs.access');
    assert.equal(q.get('code_challenge_method'),'S256');
    challenge=q.get('code_challenge');
    return route.fulfill({status:302,headers:{location:cb+'?code=test&state='+(bad?'wrong':q.get('state'))}});
   }
   if(enabled && u.origin===login && u.pathname==='/oauth2/token'){
    const body=new URLSearchParams(req.postData());
    assert.equal(createHash('sha256').update(body.get('code_verifier')).digest('base64url'),challenge);
    assert.equal(body.get('client_id'),cfg.clientId);
    assert(!body.has('client_secret'));
    tokens++;
    return route.fulfill({headers:{'access-control-allow-origin':app},json:{access_token:'mock-token',token_type:'Bearer',expires_in:900}});
   }
   if(enabled && u.origin===login && u.pathname==='/logout'){
    assert.equal(q.get('logout_uri'),app+'/');
    return route.fulfill({status:302,headers:{location:app+'/'}});
   }
   unexpected++;return route.abort();
  });
  await page.goto(app);
  assert(await page.isDisabled('#login'));
  enabled=true;
  await page.reload();
  await page.click('#login');
  await page.getByText(/Phiên không hợp lệ/).waitFor();
  assert.equal(tokens,0);
  bad=false;
  await page.click('#login');
  await page.waitForSelector('#logout');
  assert.equal(page.url(),app+'/');
  assert.equal(tokens,1);
  assert.equal(await page.evaluate(()=>sessionStorage.length+localStorage.length),0);
  await page.click('#logout');
  await page.waitForSelector('#login');
  assert.equal(unexpected,0);
  console.log('PASS HOLD, pinned client, state rejection, PKCE, callback cleanup, volatile token, logout. All traffic intercepted.');
 }finally{await browser.close()}
})().catch(e=>{console.error(e.message);process.exitCode=1});
