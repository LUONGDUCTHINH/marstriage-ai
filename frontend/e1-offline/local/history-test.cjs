// Use only after test.cjs and a restart on the same disposable HOME.
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {chromium}=require('playwright');
const [url,out]=process.argv.slice(2);
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(url));
const read=name=>fs.readFileSync(path.join(out,name));
const record=JSON.parse(read('history.json'));
const job=record.source.job_id;
async function run(){
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,args:['--disable-background-networking']});
  const errors=[];
  try{
    const page=await browser.newPage({viewport:{width:390,height:844},serviceWorkers:'block'});
    page.setDefaultTimeout(5000);
    page.on('pageerror',e=>errors.push(e.message));
    await page.route('**/*',r=>{
      const u=new URL(r.request().url());
      if(u.origin===url && u.pathname!=='/infer')return r.continue();
      errors.push('Unexpected request '+u.pathname);
      return r.abort();
    });
    const el=id=>page.locator('#'+id);
    async function download(id){
      const [d]=await Promise.all([page.waitForEvent('download'),el(id).click()]);
      return fs.readFileSync(await d.path());
    }
    const select=id=>page.locator('[data-job="'+id+'"]').click();
    await page.goto(url);
    await page.locator('[data-job="'+job+'"]').waitFor();
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    await page.locator('#recent img').first().evaluate(img=>img.decode());
    await page.screenshot({path:path.join(out,'archive.png'),fullPage:true});
    await select(job);
    await el('closed').waitFor();
    assert.equal(await el('state').textContent(),'Đã chỉnh sửa');
    assert.equal(parseInt(await el('diff').textContent()),35);
    assert.deepEqual(await download('download'),read('corrected.png'));
    assert.deepEqual(await download('prediction'),read('prediction.png'));
    await el('audit').click();
    assert.deepEqual(JSON.parse(await download('export')),record);
    console.log('PASS restart, original, correction, history and timestamps unchanged without inference');
    const event=record.items[0];
    const post=(body,route='/review',token=true)=>page.evaluate(async({body,route,token})=>{
      const res=await fetch(route,{method:'POST',headers:{'Content-Type':'application/json',
        'X-E1-Session':token?document.querySelector('#localInput').dataset.token:'invalid'},body:JSON.stringify(body)});
      return res.status;
    },{body,route,token});
    const req={job_id:job,request_id:event.request_id,expected_revision:0,
      decision:'CORRECT',comment:event.comment,mask:read('corrected.png').toString('base64')};
    assert.equal(await post(req),200);
    assert.equal(await post({...req,comment:'changed'}),409);
    assert.equal(await post({...req,mask:'bm90LXBuZw=='}),400);
    assert.equal(await post({...req,mask:read('prediction.png').toString('base64')}),400);
    for(const endpoint of ['/open','/history','/review'])assert.equal(await post({},endpoint,false),403);
    assert.equal(await post({job_id:'0'.repeat(32)},'/open'),404);
    console.log('PASS replay, conflicts, rejected masks, session and missing result');
    await page.reload();
    await page.locator('#recent button').first().waitFor();
    const ids=JSON.parse(read('test-jobs.json'));
    assert.equal(new Set([job,...ids]).size,3);
    const approve={job_id:ids[0],request_id:'a'.repeat(32),expected_revision:0,decision:'APPROVE',comment:'',mask:null};
    assert.deepEqual((await Promise.all([post(approve),post({...approve,request_id:'b'.repeat(32)})])).sort(),[200,409]);
    await select(ids[1]);
    await el('human').click();
    await page.locator('[data-action=REJECT]').click();
    await el('comment').fill('Xem lại lớp đá lớn');
    await el('submit').click();await el('confirm').click();
    await el('closed').waitFor();
    await page.reload();
    await select(ids[1]);
    await el('human').click();
    assert.equal(await el('state').textContent(),'Đã từ chối');
    await el('audit').click();
    assert.equal(await page.locator('#events article').count(),1);
    assert.deepEqual(errors,[]);
    console.log('PASS competing submissions, rejection after reload, one event, no outbound requests');
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
