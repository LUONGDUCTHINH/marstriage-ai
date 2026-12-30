const {chromium}=require('playwright');
const assert=require('node:assert/strict'), fs=require('node:fs'), path=require('node:path'), http=require('node:http');
const root=path.resolve(__dirname,'../../..');
const pageText=fs.readFileSync(path.join(root,'artifacts/e1_38/preview.html'),'utf8');
const fixture=JSON.parse(pageText.match(/id="data">([^<]+)</)[1].replaceAll('1'.repeat(32),'3'.repeat(32)));
const replay=process.env.E1_REPLAY_70==='1';
const saved=path.join(root,'artifacts/e1_70');
const sample=replay?fs.readFileSync(path.join(saved,'Mars.jpg')):Buffer.from(JSON.parse(pageText.match(/id="data">([^<]+)</)[1]).image,'base64');
if(replay){
  const digest=require('node:crypto').createHash('sha256').update(sample).digest();
  Object.assign(fixture.body,{size_bytes:sample.length,content_type:'image/jpeg',sha256:digest.toString('hex')});
  const upload=fixture.created.upload;
  upload.url=upload.url.replace('image.png','image.jpg');
  Object.assign(upload.headers,{'Content-Type':'image/jpeg','Content-Length':String(sample.length),'x-amz-checksum-sha256':digest.toString('base64')});
}
const hidden=process.env.E1_HIDE_VERSION==='1';
const app='http://localhost:5173',port=Number(process.env.E1_TEST_PORT);
assert(Number.isInteger(port)&&port>0&&port<65536);
function local(url,method='GET',body=null,headers={}){
  return new Promise((resolve,reject)=>{
    const req=http.request({hostname:'127.0.0.1',port,path:url,method,headers:{Host:'localhost:'+port,...headers}},res=>{
      const parts=[];
      res.on('data',part=>parts.push(part));
      res.on('end',()=>resolve({status:res.statusCode,contentType:res.headers['content-type'],body:Buffer.concat(parts)}));
    });
    req.on('error',reject);req.end(body);
  });
}
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,args:['--disable-background-networking']});
 try{
  const page=await browser.newPage({serviceWorkers:'block'});
  page.setDefaultTimeout(11000);
  const errors=[],counts={create:0,put:0,claim:0,confirm:0};
  page.on('pageerror',e=>errors.push(e.message));
  const headers={'access-control-allow-origin':app,'access-control-expose-headers':'x-amz-version-id'};
  await page.route('**/*',async route=>{
    try{
      const r=route.request(),u=new URL(r.url()),h=await r.allHeaders(),data=r.postDataBuffer();
      if(u.origin===app){
        const dest=u.pathname;
        if(r.method()==='GET'){
          assert(['/aws','/auth/callback'].includes(dest));
          const result=await local(dest);
          assert.equal(result.status,200);
          // Replace only external origins with reserved test hosts from CONFIG.
          return route.fulfill({...result,body:result.body.toString().replace('"runtime": "ONE_JOB"','"runtime": "REHEARSAL"')});
        }
        assert(['/claim','/confirm','/outcome'].includes(dest));
        assert.equal(h.origin,app);
        const body=data||Buffer.alloc(0);
        const opts={'Content-Type':h['content-type'],'Content-Length':body.length,Origin:'http://localhost:'+port,'X-E1-Session':h['x-e1-session']};
        if(dest==='/claim'){counts.claim++;assert.deepEqual(body,sample)}
        else{
          opts['X-E1-Receipt']=h['x-e1-receipt'];
          assert.equal((await local(dest,'POST',body,{...opts,'X-E1-Receipt':'bad'})).status,403);
        }
        if(dest==='/confirm'){counts.confirm++;assert.equal(body.toString(),hidden?'':'offline-input')}
        const result=await local(dest,'POST',body,opts);
        if(dest!=='/outcome')assert.equal((await local(dest,'POST',body,opts)).status,409);
        return route.fulfill(result);
      }
      if(u.origin==='https://login.invalid' && u.pathname==='/oauth2/authorize'){
        const back=app+'/auth/callback?code=offline&state='+u.searchParams.get('state');
        return route.fulfill({contentType:'text/html',body:'<script>location.replace('+JSON.stringify(back)+')</script>'});
      }
      if(u.origin==='https://login.invalid' && u.pathname==='/oauth2/token'){
        return route.fulfill({headers,json:{token_type:'Bearer',access_token:'offline',expires_in:600,scope:'marstriage-api/jobs.access'}});
      }
      if(u.origin==='https://api.invalid'){
        assert.equal(u.pathname,'/web/jobs');
        assert.equal(h.authorization,'Bearer offline');
        assert.deepEqual(r.postDataJSON(),fixture.body);
        counts.create++;return route.fulfill({headers,json:fixture.created});
      }
      assert.equal(u.origin,'https://objects.invalid');
      assert.equal(r.method(),'PUT');assert.deepEqual(data,sample);
      counts.put++;
      return route.fulfill({headers:hidden?headers:{...headers,'x-amz-version-id':'offline-input'},body:''});
    }catch(e){errors.push(e.message.slice(0,120));console.error(errors.at(-1));await route.abort()}
  });
  await page.goto(app+'/aws');
  const entries=await page.evaluate(()=>history.length);
  await page.setInputFiles('#image',replay?path.join(saved,'Mars.jpg'):{name:'demo.png',mimeType:'image/png',buffer:sample});
  await page.waitForSelector('#preview');
  await page.click('#login');
  await page.waitForSelector('#submitJob:enabled');
  assert.equal(page.url(),app+'/aws');
  assert.equal(await page.evaluate(()=>history.length),entries);
  assert.equal(await page.evaluate(()=>sessionStorage.getItem('e1.pkce.v1')),null);
  assert.equal(counts.create,0);
  await page.evaluate(()=>{const btn=document.querySelector('#submitJob');btn.click();btn.click()});
  await page.waitForSelector('#workspace');
  assert.equal(page.url(),app+'/aws');
  assert.equal(page.context().pages().length,1);
  assert.equal(await page.locator('#login').isHidden(),true);
  assert.equal(await page.locator('#preview').isHidden(),true);
  assert.deepEqual(counts,{create:1,put:1,claim:1,confirm:1});
  assert.equal(await page.locator('#layers button').count(),5);
  if(replay){
    const evidence=path.join(root,'artifacts/e1_71');
    fs.mkdirSync(evidence,{recursive:true,mode:0o700});
    assert.match(await page.textContent('#notice'),/13\/13/);
    await page.screenshot({path:path.join(evidence,hidden?'hidden.png':'visible.png'),fullPage:true});
  }
  await page.click('#notice summary');
  assert.equal(await page.locator('#notice details div').count(),13);
  if(replay){
    for(const name of Object.keys(fixture.result.files)){
      // Space out the 13 file saves to avoid Chrome throttling bulk downloads.
      await new Promise(resolve=>setTimeout(resolve,1100));
      const [file]=await Promise.all([page.waitForEvent('download'),page.getByText('Tải '+name,{exact:true}).click()]);
      assert.equal(file.suggestedFilename(),name);
      assert.ok(fs.readFileSync(await file.path()).equals(fs.readFileSync(path.join(saved,'results',name))));
    }
    console.log('PASS E1.70 Mars.jpg and 13 byte-identical downloads');
  } else {
    const [download]=await Promise.all([page.waitForEvent('download'),page.getByText('Tải overlay.png',{exact:true}).click()]);
    assert.equal(download.suggestedFilename(),'overlay.png');
    assert.deepEqual(fs.readFileSync(await download.path()),Buffer.from(fixture.assets['overlay.png'],'base64'));
  }
  assert.deepEqual(errors,[]);
  console.log(hidden?'Hidden version':'Exposed version','PASS same tab, PKCE, one claim/create/PUT/confirm, duplicate denied, 13 verified files, 5 layers');
 }finally{await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
