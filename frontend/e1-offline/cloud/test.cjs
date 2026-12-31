const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {createHash}=require('node:crypto');
const fs=require('node:fs'), path=require('node:path');
const demand=process.argv.includes('--demand');
const windowCase=process.argv.includes('--window');
const candidate=process.argv.includes('--candidate');
const dual=process.argv.includes('--dual');
const dir=path.resolve(__dirname,demand?'../../../artifacts/e1_73':dual?'../../../artifacts/e1_62':process.argv.includes('--demo')?'../../../artifacts/e1_60':windowCase?'../../../artifacts/e1_58':candidate?'../../../artifacts/e1_47':'../../../artifacts/e1_40');
const html=fs.readFileSync(path.join(dir,candidate?'mock.html':'index.html'),'utf8');
const preview=fs.readFileSync(path.resolve(dir,'../e1_38/preview.html'),'utf8');
const fixture=JSON.parse(preview.match(/id="data">([^<]+)<\/script>/)[1]);
const app='http://localhost:5173', callback=app+'/auth/callback';
const api='https://api.invalid', login='https://login.invalid', objects='https://objects.invalid';
const scope='marstriage-api/jobs.access';
const sha=data=>createHash('sha256').update(data).digest();
const sample=Buffer.from(fixture.image,'base64');

async function main(){
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,args:['--disable-background-networking']});
  try{
    const context=await browser.newContext({serviceWorkers:'block'});
    const p=await context.newPage();
    p.setDefaultTimeout(7000);
    const errors=[];
    p.on('pageerror',e=>errors.push(e.message));
    let refreshes=0;
    let challenge,state,redirect,mode='',tokens=0,creates=0,puts=0,gets=0,polls=0,step=0,f;
    const headers={'access-control-allow-origin':app,'access-control-expose-headers':'x-amz-version-id','cache-control':'no-store'};
    // A fulfilled HTTP redirect can bypass routing and reach another local server.
    const navigate=(route,url)=>route.fulfill({contentType:'text/html',headers:{'referrer-policy':'no-referrer'},
      body:'<script>location.replace('+JSON.stringify(url)+')</script>'});
    async function respond(route){
      const r=route.request(), u=new URL(r.url()), q=u.searchParams, h=await r.allHeaders();
      const method=r.method();
      const json=data=>route.fulfill({headers,json:data});
      if((dual||process.argv.includes('--demo')) && u.origin===app && u.pathname==='/claim'){
        assert.equal(h['x-e1-session'],'offline-claim');
        assert.deepEqual(r.postDataBuffer(),sample);
        assert.equal(method,'POST');
        return route.fulfill({status:204});
      }
      assert(!h.cookie && !h['x-e1-session'] && !h.referer);
      if(u.origin===app && ['/', '/auth/callback'].includes(u.pathname))
        return route.fulfill({contentType:'text/html',body:html,headers:{'cache-control':'no-store'}});
      if(u.origin!==api)assert(!h.authorization);
      if(u.origin===login && u.pathname==='/oauth2/authorize'){
        assert.equal(q.get('code_challenge_method'),'S256');
        assert.equal(q.get('redirect_uri'),callback);
        assert.equal(q.get('client_id'),'offline');
        assert.equal(q.get('scope'),scope);
        assert.equal(q.get('response_type'),'code');
        assert(!q.has('code_verifier'));
        challenge=q.get('code_challenge');
        assert.notEqual(state,q.get('state'));
        state=q.get('state');
        assert.match(state,/^[\w-]{43}$/);
        redirect=callback+'?code=demo&state='+state;
        if(mode==='state')redirect+='x';
        if(mode==='duplicate')redirect+='&code=other';
        if(mode==='error')redirect+='&error=access_denied';
        return navigate(route,redirect);
      }
      if(u.origin===login && u.pathname==='/oauth2/token'){
        const body=new URLSearchParams(r.postData());
        if(demand && body.get('grant_type')==='refresh_token'){
          assert.equal(body.get('refresh_token'),'test-refresh');
          refreshes++;
          return json({token_type:'Bearer',access_token:'test-access',expires_in:900,scope});
        }
        tokens++;
        assert.equal(method,'POST');
        assert.equal(body.get('code'),'demo');
        assert.equal(body.get('client_id'),'offline');
        assert.equal(body.get('grant_type'),'authorization_code');
        assert.equal(body.get('redirect_uri'),callback);
        assert(!body.has('client_secret'));
        assert.equal(sha(body.get('code_verifier')).toString('base64url'),challenge);
        return json({token_type:'Bearer',access_token:'test-access',id_token:'test-id',refresh_token:'test-refresh',
          expires_in:demand?65:mode==='expired'?1:mode==='short'?600:900,scope:mode==='scope'?'openid':scope});
      }
      if(u.origin===login && u.pathname==='/logout'){
        assert.equal(q.get('logout_uri'),app+'/');
        assert.equal(q.get('client_id'),'offline');
        return navigate(route,app+'/');
      }
      if(u.origin===api){
        assert.equal(h.authorization,'Bearer test-access');
        if(u.pathname==='/web/jobs' && method==='POST'){
          if(demand && mode==='quota')return route.fulfill({status:429,headers,json:{message:'Daily quota reached'}});
          creates++;
          if(mode==='denied')return route.fulfill({status:403,headers,body:'{}'});
          const input=r.postDataJSON();
          if(demand)assert.match(input.request_id,/^e173[a-f0-9]{28}$/);
          else assert.equal(input.request_id,'3'.repeat(32));
          f=JSON.parse(JSON.stringify(fixture).replaceAll(fixture.body.request_id,input.request_id));
          assert.deepEqual(input,f.body);
          assert.equal(step++,0);
          return json(f.created);
        }
        const base='/web/jobs/'+f.body.request_id;
        if(method==='POST' && u.pathname===base+'/complete-upload'){
          assert.equal(step++,2);
          return json(f.done);
        }
        assert.equal(method,'GET');
        assert.equal(step,3);
        if(u.pathname===base)return json(polls++===0?f.pending:f.ready);
        assert.equal(u.pathname,base+'/results');
        assert.equal(polls,2);
        step++;
        return json(f.result);
      }
      assert.equal(u.origin,objects);
      if(method==='PUT'){
        puts++;
        assert.equal(step++,1);
        assert.equal(r.url(),f.created.upload.url);
        assert.deepEqual(r.postDataBuffer(),sample);
        // Interception occurs before Chromium sets the forbidden Content-Length header.
        for(const [k,v] of Object.entries(f.created.upload.headers)){
          if(k==='Content-Length')assert.equal(String(r.postDataBuffer().length),v);
          else assert.equal(h[k.toLowerCase()],v,k);
        }
        return route.fulfill({headers:(dual||demand)?headers:{...headers,'x-amz-version-id':f.done.input_version_id},body:''});
      }
      assert.equal(method,'GET');
      assert.equal(step,4);
      const name=u.pathname.split('/').pop(), ref=f.result.files[name];
      assert.equal(r.url(),ref.url);
      gets++;
      return route.fulfill({headers:{...headers,'x-amz-version-id':ref.version_id},
        contentType:ref.content_type,body:Buffer.from(f.assets[name],'base64')});
    }
    await context.route('**/*',async route=>{
      try{await respond(route)}catch(e){errors.push(e.message);console.error(e.message);await route.abort()}
    });
    if(candidate){
    const hold=await context.newPage();
    const held=fs.readFileSync(path.join(dir,'index.html'),'utf8');
    assert(!held.includes('OWNER_DIGEST'));
    let traffic=0;
    await hold.route('**/*',r=>{
      if(r.request().url()===callback+'?code=test')return r.fulfill({contentType:'text/html',body:held});
      traffic++;return r.abort();
    });
    await hold.goto(callback+'?code=test');
    await hold.getByText(/Đã nạp cấu hình Cloud/).waitFor();
    assert.equal(hold.url(),app+'/');
    assert(await hold.isDisabled('#login'));
    assert.equal(traffic,0);
    await hold.close();
    }
    await p.goto(app);
    if(demand){
      const choose=()=>p.setInputFiles('#image',{name:'sample.png',mimeType:'image/png',buffer:sample});
      await choose();
      await p.waitForSelector('#preview');
      await p.click('#login');
      await p.waitForSelector('#logout');
      const ids=new Set();
      for(let n=1;n<=2;n++){
        if(n===2)await choose();
        await p.waitForSelector('#submitJob:enabled');
        await p.evaluate(()=>{const btn=document.querySelector('#submitJob');btn.click();btn.click()});
        await p.waitForSelector('#workspace');
        ids.add(f.body.request_id);
        assert.equal(await p.locator('#notice details button').count(),13);
        assert.equal(await p.locator('#layers button').count(),5);
        assert.deepEqual([creates,puts,gets,tokens],[n,n,13*n,1]);
        assert.equal(p.url(),app+'/aws');
        step=polls=0;
      }
      assert.equal(ids.size,2);
      assert.equal(refreshes,1);
      assert.equal(await p.evaluate(()=>sessionStorage.length+localStorage.length),0);
      mode='quota';
      await choose();
      await p.click('#submitJob');
      await p.getByText(/Đã đủ 10 lượt/).waitFor();
      assert.equal(puts,2);
      assert(await p.isHidden('#workspace'));
      assert.deepEqual(errors,[]);
      console.log('PASS offline demand: PKCE, draft, two jobs, double-click, 26 files, 5 layers');
      return;
    }
    const times=await p.evaluate(async f=>{
      const run=async finish=>{
        let elapsed=0, polls=0, creates=0;
        const analyze=awsJob({apiOrigin:'https://api.invalid',bucketOrigin:'https://objects.invalid',
          token:()=>'offline',now:()=>elapsed,pause:async ms=>{elapsed+=ms},progress:()=>{},
          send:async(url,opts)=>{
            if(opts.method==='PUT')return new Response(null,{headers:{'x-amz-version-id':f.done.input_version_id}});
            if(url.endsWith('/jobs')){creates++;return Response.json(f.created)}
            if(url.endsWith('/complete-upload'))return Response.json(f.done);
            if(url.endsWith('/results'))throw Error('reached-results');
            polls++;return Response.json(elapsed>=finish?f.ready:f.pending);
          }});
        try{await analyze(bytes(f.image).buffer,'image/png',f.body.request_id)}
        catch(e){return [elapsed,polls,creates,e.message==='reached-results']}
      };
      return [await run(720000),await run(Infinity)];
    },fixture);
    assert.deepEqual(times,[[720000,145,1,true],[840000,169,1,false]]);
    if(dual){
      const safety=await p.evaluate(async()=>{
        const cfg=JSON.parse(document.getElementById('data').textContent);
        const file=new File(['offline'],'test.png',{type:'image/png'});
        const attempt=async(state,config,expired=false)=>{
          const draft=await saveDraft(file,state,cfg);
          if(expired){
            const row=await draftStore(state);
            await draftStore(state,{...row,until:Date.now()-1});
          }
          try{await restoreDraft({state,draft},config);return false}
          catch{return (await draftStore(state))===undefined}
        };
        return [await attempt('wrong-job',{...cfg,approvedJob:'9'.repeat(32)}),
          await attempt('wrong-window',{...cfg,claimToken:'another'}),
          await attempt('expired',cfg,true)];
      });
      assert.deepEqual(safety,[true,true,true]);
    }
    const rejected=async()=>{
      await p.getByText(/Phiên đăng nhập không hợp lệ/).waitFor();
      assert.equal(p.url(),app+'/');
      assert(await p.isHidden('#selectImage'));
    };
    await p.evaluate(()=>{
      sessionStorage.setItem('e1.pkce.v1',JSON.stringify({
        state:'expired',verifier:'x'.repeat(43),callback:location.origin+'/auth/callback',
        clientId:'offline',issuerOrigin:'https://login.invalid',time:Date.now()-301000
      }));
    });
    await p.goto(callback+'?code=demo&state=expired');
    await rejected();
    assert.equal(tokens,0);
    for(mode of ['state','duplicate','error','expired','scope']){
      await p.click('#login');
      await rejected();
    }
    assert.equal(tokens,2);
    mode='';
    await p.click('#login');
    await p.waitForSelector('#logout');
    await p.goto(redirect);
    await rejected();
    assert.equal(tokens,3);
    await p.click('#login');
    await p.waitForSelector('#logout');
    assert.equal(p.url(),app+'/');
    assert.equal(await p.evaluate(()=>sessionStorage.length+localStorage.length),0);
    const choose=buffer=>p.setInputFiles('#image',{name:'sample.png',mimeType:'image/png',buffer});
    await p.click('#logout');
    await p.waitForSelector('#login');
    mode='short';
    await p.click('#login');
    await p.waitForSelector('#logout');
    await choose(sample);
    await p.click('#submitJob');
    await p.getByText(/Phiên còn quá ngắn/).waitFor();
    assert.equal(creates,0);
    await p.click('#logout');
    await p.waitForSelector('#login');
    mode='';
    if(dual){
      await choose(Buffer.from('bad'));
      await p.getByText(/Ảnh không hợp lệ/).waitFor();
      assert(await p.isDisabled('#submitJob'));
      await choose(sample);
      await p.waitForSelector('#preview');
      assert(await p.isDisabled('#submitJob'));
    }
    await p.click('#login');
    await p.waitForSelector('#logout');
    if(!dual){
      await choose(Buffer.from('bad'));
      if(await p.isEnabled('#submitJob'))await p.click('#submitJob');
      await p.getByText(/Ảnh không hợp lệ/).waitFor();
      await choose(sample);
    }
    await p.waitForSelector('#submitJob:enabled');
    if(dual){
      await p.waitForSelector('#preview');
      assert.equal(await p.evaluate(()=>sessionStorage.length+localStorage.length),0);
    }
    assert.deepEqual([creates,puts,gets],[0,0,0]);
    await p.evaluate(()=>{document.querySelector('#submitJob').click();document.querySelector('#submitJob').click()});
    await p.waitForSelector('#workspace',{timeout:14000});
    assert.deepEqual([creates,puts,gets],[1,1,13]);
    assert.equal(await p.textContent('#score'),'0,0011');
    await p.locator('#layers button').last().click();
    assert.equal(await p.textContent('#rightTag'),'Phân đoạn');
    await p.screenshot({path:path.join(dir,'desktop.png'),fullPage:true});
    await p.setViewportSize({width:390,height:844});
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await p.screenshot({path:path.join(dir,'mobile.png'),fullPage:true});
    await p.click('#logout');
    await p.waitForSelector('#login');
    assert(await p.isHidden('#workspace'));
    mode='denied';
    await p.click('#login');
    await p.waitForSelector('#logout');
    await choose(sample);
    await p.click('#submitJob');
    await p.getByText(/Đã dừng theo dõi/).waitFor();
    assert(await p.isDisabled('#submitJob'));
    assert(await p.isHidden('#workspace'));
    assert.deepEqual([creates,puts,gets],[2,1,13]);
    assert.deepEqual(errors,[]);
    console.log('PASS PKCE S256, state, duplicate code, denial, TTL, scope, replay, upload, double-click, 13 downloads, viewer, mobile and logout. All requests intercepted.');
  }finally{await browser.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1});
