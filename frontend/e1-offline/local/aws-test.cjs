const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const {pathToFileURL}=require('node:url');
const path=require('node:path');
(async()=>{
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,args:['--disable-background-networking']});
  try{
    const page=await browser.newPage({serviceWorkers:'block'});
    page.setDefaultTimeout(5000);
    const url=pathToFileURL(path.resolve(__dirname,'../../../artifacts/e1_38/preview.html')).href;
    const errors=[];
    page.on('pageerror',e=>errors.push(e.message));
    page.on('console',m=>{if(m.type()==='error')errors.push(m.text().slice(0,150))});
    await page.route('**/*',r=>{
      if(r.request().url()===url)return r.continue();
      errors.push('external request');
      return r.abort();
    });
    await page.goto(url);
    assert.deepEqual(errors,[]);
    await page.click('#replay');
    await page.waitForSelector('#workspace');
    assert.equal(await page.textContent('#score'),'0,0011');
    await page.locator('#layers button').last().click();
    assert.equal(await page.textContent('#rightTag'),'Phân đoạn');
    await page.setViewportSize({width:390,height:844});
    assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    const failed=await page.evaluate(async()=>{
      const cases={
        host:f=>f.created.upload.url='https://evil.invalid/',
        checksum:f=>f.created.upload.headers['x-amz-checksum-sha256']='bad',
        extraHeader:f=>f.created.upload.headers.Authorization='bad',
        input:f=>f.done.input_version_id='changed',
        owner:f=>f.ready.job_id='9'.repeat(32),
        failed:f=>f.ready.status='FAILED',
        timeout:f=>f.ready.status='RUNNING',
        missing:f=>delete f.result.files['result.json'],
        duplicate:f=>f.result.files['result.json'].url+='&versionId=duplicate',
        otherRun:f=>f.result.files['result.json'].url=f.result.files['result.json'].url.replace('2'.repeat(32),'3'.repeat(32)),
        version:f=>f.result.files['result.json'].version_id='bad',
        outside:f=>f.result.files['result.json'].url=f.result.files['result.json'].url.replace('objects.invalid','evil.invalid'),
        corrupt:f=>f.assets['mask_ids.png']='AAAA'+f.assets['mask_ids.png'].slice(4)
      };
      const failures=[];
      for(const [name,change] of Object.entries(cases)){
        const f=structuredClone(fixture);
        change(f);
        let posts=0,puts=0,gets=0,unsafe=false;
        const transport=replayTransport(f);
        try{
          await replay(f,(url,opt)=>{
            if(opt.method==='POST')posts++;
            if(opt.method==='PUT')puts++;
            if(opt.method==='GET' && url.startsWith('https://objects.invalid'))gets++;
            if(url.includes('evil.invalid'))unsafe=true;
            return transport(url,opt);
          });
          failures.push(name);
        }catch{
          if(posts>2 || puts>1 || unsafe || (gets && name!=='corrupt'))failures.push(name);
        }
      }
      return failures;
    });
    assert.deepEqual(failed,[]);
    await page.reload();
    await page.evaluate(()=>{fixture.ready.sha256='bad'});
    await page.click('#replay');
    await page.getByText('Không xác minh được dữ liệu. Đã ẩn kết quả.').waitFor();
    assert(await page.isHidden('#workspace'));
    assert.deepEqual(errors,[]);
    console.log('PASS desktop/mobile, segmentation, score, 13 negative cases, UI fail closed, no external requests');
  }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
