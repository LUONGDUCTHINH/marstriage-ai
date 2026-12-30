const {chromium}=require('playwright'),assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,args:['--disable-background-networking']});
 try{
  const origin='http://localhost:5173',errors=[];
  const page=await browser.newPage({serviceWorkers:'block',viewport:{width:1344,height:810}});
  page.setDefaultTimeout(8000);
  page.on('pageerror',e=>errors.push(e.message));
  await page.context().route('**/*',r=>{
    if(new URL(r.request().url()).origin!==origin){errors.push('external');return r.abort()}
    return r.continue();
  });
  await page.goto(origin);
  await page.waitForSelector('#pick');
  assert.equal(await page.textContent('.switch [aria-current]'),'Local');
  const token=await page.getAttribute('#localInput','data-token');
  const step=await page.evaluate(async token=>{
    const res=await fetch('/claim',{method:'POST',headers:{'X-E1-Session':token,'Content-Type':'application/octet-stream'},body:'invalid'});
    return res.status;
  },token);
  assert.equal(step,404);
  await page.click('.switch a[href="/aws"]');
  assert(await page.isVisible('#hold'));
  assert.equal(await page.locator('#login,#submitJob').count(),0);
  const requests=[];
  page.on('request',r=>{if(/^https?:/.test(r.url()))requests.push(r.method())});
  await page.setInputFiles('#holdImage',{name:'bad.png',mimeType:'image/png',buffer:Buffer.from('bad')});
  await page.getByText(/Ảnh không hợp lệ/).waitFor();
  await page.setInputFiles('#holdImage','artifacts/e1_59/results/input_resized.png');
  await page.waitForSelector('#holdPreview');
  assert.deepEqual(requests,[]);
  await page.screenshot({path:'artifacts/e1_64/hold.png'});
  await page.setViewportSize({width:375,height:812});
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.click('.switch a[href="/"]');
  await page.waitForSelector('#pick');
  const saved=page.locator('#recent button').first();
  if(await saved.count()){
    await saved.click();await page.waitForSelector('#workspace');
    assert.equal(await page.locator('#layers button').count(),5);
  }
  await page.goto(origin+'/aws?runtime=ONE_JOB');
  assert(await page.isVisible('#hold'));
  for(const path of ['/auth/callback?code=fake','/mock/login']){
    assert.equal((await page.request.get(origin+path)).status(),404);
  }
  await page.goto(origin+'/E1.59.html');
  await page.waitForSelector('#workspace');
  assert.match(await page.textContent('#notice'),/13\/13/);
  assert.deepEqual(errors,[]);
  console.log('PASS Local, Cloud HOLD, navigation, mobile, blocked claim/callback/mock, archive and loopback only');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
