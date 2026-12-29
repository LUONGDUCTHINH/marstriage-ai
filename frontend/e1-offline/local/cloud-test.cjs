const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const path=require('node:path');
const [url,out,sample]=process.argv.slice(2);
async function run(){
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,args:['--disable-background-networking']});
  const p=await browser.newPage({viewport:{width:1360,height:960},serviceWorkers:'block'});
  const errors=[],external=[],calls=[];
  const el=id=>p.locator('#'+id);
  const shot=name=>p.screenshot({path:path.join(out,'shots',name+'.png'),fullPage:true});
  const reload=async id=>Promise.all([p.waitForEvent('load'),el(id).click()]);
  let fault='';
  p.setDefaultTimeout(12000);
  p.on('pageerror',e=>{errors.push(e.message);console.error(e.message)});
  p.on('dialog',d=>d.accept());
  await p.route('**/*',async r=>{
    const u=new URL(r.request().url());
    if(u.origin!==url){external.push(u.origin);return r.abort()}
    calls.push(r.request().method()+' '+u.pathname);
    if(fault && u.pathname.endsWith('/results')){
      const response=await r.fetch({maxRedirects:0});
      const data=await response.json();
      const ref=data.files['mask_ids.png'];
      if(fault==='outside')ref.url='https://external.invalid/bad';
      if(fault==='corrupt'){ref.sha256='0'.repeat(64);ref.version_id='mock-'+ref.sha256}
      if(fault==='missing')delete data.files['mask_ids.png'];
      return r.fulfill({response,json:data});
    }
    return r.continue();
  });
  try{
    await p.goto(url);
    await el('archiveStatus').filter({hasText:'Chưa có'}).waitFor();
    await shot('local');
    await reload('cloudMode');
    assert.equal(await el('cloudMode').getAttribute('aria-pressed'),'true');
    assert(await el('pick').isHidden());
    const auth=await p.evaluate(async()=>[
      (await fetch('/mock/web/jobs')).status,
      (await fetch('/mock/web/reviews',{headers:{'X-E1-Session':$('localInput').dataset.token}})).status]);
    assert.deepEqual(auth,[403,401]);
    await shot('signin');
    await reload('sessionButton');
    await el('archiveStatus').filter({hasText:'Chưa có'}).waitFor();
    await shot('cloud');
    await el('example').click();
    await el('jobProgress').filter({hasText:'CPU'}).waitFor();
    await shot('processing');
    await p.reload();
    assert.equal(calls.filter(s=>s==='POST /mock/web/jobs').length,1);
    assert.equal(calls.filter(s=>s.endsWith('/complete-upload')).length,1);
    await el('workspace').waitFor({timeout:90000});
    assert.equal(calls.filter(s=>s.startsWith('GET /mock/objects/')).length,13);
    assert(calls.some(s=>s.startsWith('PUT /mock/upload/')));
    assert(calls.some(s=>s.endsWith('/complete-upload')));
    assert.equal(await el('score').textContent(),'0,0019');
    await shot('result');
    console.log('PASS login, PUT, completion, polling, 13 downloads and checksums');
    await el('human').click();
    await p.locator('[data-action=CORRECT]').click();
    await el('comment').fill('Chỉnh sửa trong phiên thử');
    const id=await p.evaluate(()=>active.ids[0]);
    await p.locator('#palette button').nth((id+1)%4).click();
    await el('editMap').click({position:{x:1,y:1}});
    await el('submit').click();
    assert(!(await el('confirmText').innerText()).includes('SQLite'));
    await el('confirm').click();
    await el('download').waitFor();
    await shot('correction');
    await reload('again');
    const recent=p.locator('#recent button').first();
    await recent.waitFor();
    const job=await recent.getAttribute('data-job');
    const isolated=await p.evaluate(async job=>{
      const headers={'X-E1-Session':$('localInput').dataset.token,'Content-Type':'application/json'};
      const login=await (await fetch('/mock/login',{method:'POST',headers,body:'{}'})).json();
      headers.Authorization='Bearer '+login.access_token;
      const status=(await fetch('/mock/web/jobs/'+job,{headers})).status;
      await fetch('/mock/logout',{method:'POST',headers,body:'{}'});
      return status;
    },job);
    assert.equal(isolated,404);
    await recent.click();
    await el('download').waitFor();
    assert.equal(await p.evaluate(()=>current().event.comment),'Chỉnh sửa trong phiên thử');
    await reload('again');
    for(const [kind,message] of [['outside','Liên kết'],['missing','Thiếu tệp'],['corrupt','SHA-256']]){
      fault=kind;
      await recent.click();
      await el('notice').filter({hasText:message}).waitFor();
      assert(await el('workspace').isHidden());
    }
    fault='';
    console.log('PASS correction, reload, cross-session denial, unsafe URL, missing output and corrupt data');
    await p.setViewportSize({width:360,height:820});
    await p.reload();
    await recent.waitFor();
    await shot('mobile');
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await el('file').setInputFiles(sample);
    await el('workspace').waitFor({timeout:45000});
    await el('human').click();
    await p.locator('[data-action=APPROVE]').click();
    await el('submit').click();await el('confirm').click();
    await el('finalMessage').filter({hasText:'Đã khóa'}).waitFor();
    await reload('again');
    await p.waitForFunction(()=>document.querySelectorAll('#recent button').length===2);
    await reload('sessionButton');
    assert(await el('pick').isHidden());
    await reload('sessionButton');
    await el('archiveStatus').filter({hasText:'Chưa có'}).waitFor();
    await p.evaluate(()=>sessionStorage.setItem('e1.mock.session','expired'));
    await p.reload();
    await el('notice').filter({hasText:'hết hạn'}).waitFor();
    assert(await el('pick').isHidden());
    await reload('localMode');
    await el('archiveStatus').filter({hasText:'Chưa có'}).waitFor();
    assert.deepEqual(external,[]);assert.deepEqual(errors,[]);
    assert(!calls.includes('POST /infer')&&!calls.includes('POST /review'));
    console.log('PASS file upload, approval, mobile, logout, blank new session, Local return, zero external requests');
  }catch(e){
    console.error(await el('notice').textContent(),await el('feedback').textContent(),calls.slice(-5));
    await shot('failure');throw e
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
