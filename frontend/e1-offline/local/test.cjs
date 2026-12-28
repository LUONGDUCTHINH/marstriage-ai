const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const crypto=require('node:crypto');
const [url,out,sample]=process.argv.slice(2);
const sha=b=>crypto.createHash('sha256').update(b).digest('hex');
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(url));
async function run(){
  const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,args:['--disable-background-networking']});
  try{
    const p=await browser.newPage({viewport:{width:1360,height:960},serviceWorkers:'block'});
    const external=[],errors=[];
    p.on('pageerror',e=>errors.push(e.message));
    p.setDefaultTimeout(6500);
    let damage=false;
    await p.route('**/*',async r=>{
      const u=new URL(r.request().url());
      if(u.origin!==url){external.push(u.origin);return r.abort()}
      if(damage && u.pathname==='/infer'){
        const res=await r.fetch({maxRedirects:0});
        const data=await res.json();
        data.files['mask_ids.png'].sha256='a'.repeat(64);
        return r.fulfill({json:data});
      }
      return r.continue();
    });
    const el=id=>p.locator('#'+id);
    const shot=name=>p.screenshot({path:path.join(out,name+'.png'),fullPage:true});
    const download=async (id,filename)=>{
      const d=p.waitForEvent('download');
      await el(id).click();
      const f=await d;
      await f.saveAs(path.join(out,filename));
      return fs.readFileSync(path.join(out,filename))
    };
    await p.goto(url);
    await shot('start');
    const status=await p.evaluate(async()=>[
      (await fetch('/infer',{method:'POST',body:'no-token'})).status,
      (await fetch('/server.py')).status,
      (await fetch('/infer',{method:'POST',headers:{'X-E1-Session':document.querySelector('#localInput').dataset.token},body:'bad'})).status
    ]);
    assert.deepEqual(status,[403,404,400]);
    for(const [name,buffer,pattern] of [
      ['invalid.png',Buffer.from('not png'),/vuông/],
      ['wide.png',fs.readFileSync(path.join(out,'wide.png')),/vuông/],
      ['large.png',Buffer.alloc(10485761),/10 MiB/]
    ]){
      await el('file').setInputFiles({name,mimeType:'image/png',buffer});
      await el('notice').filter({hasText:pattern}).waitFor({timeout:30000});
      assert(await el('workspace').isHidden());
    }
    console.log('PASS input rejection, missing token, wrong content type, path isolation');
    const chooser=p.waitForEvent('filechooser');await el('pick').click();
    await (await chooser).setFiles(sample);
    await el('workspace').waitFor({timeout:60000});
    await shot('analysis');
    const report=JSON.parse(await download('report','report.json'));
    assert.equal(report.image_sha256,sha(fs.readFileSync(sample)));
    assert.equal(report.review_required,false);
    assert.equal(report.uncertainty_top10_mean_entropy,0.00188196088150683);
    assert.equal(await el('score').textContent(),'0,0019');
    const prediction=await download('prediction','prediction.png');
    assert.equal(sha(prediction),report.outputs['mask_ids.png'].sha256);
    assert.equal(sha(prediction),'5579789ab8a30f65b26f8b9af84aa90c6924a881c4207c9d95c83c4b20618a9c');
    console.log('PASS PNG input, pinned CPU score and mask, report digest');
    await el('human').click();
    assert.equal(await p.locator('#jobs button').count(),1);
    assert.equal(await el('state').textContent(),'Đánh giá tùy chọn');
    assert(await el('editMap').evaluate(c=>c.getContext('2d').getImageData(0,0,256,256).data.every((v,i)=>v===active.mask[i])));
    await p.locator('[data-action=CORRECT]').click();
    await el('comment').fill('Chỉnh thử trên ảnh tổng hợp.');
    const id=await p.evaluate(()=>active.ids[0]);
    await p.locator('#palette button').nth((id+1)%4).click();
    await el('editMap').click({position:{x:1,y:1}});
    assert(parseInt(await el('diff').textContent())>0);
    await shot('correction');
    await el('submit').click();await el('confirm').click();
    const mask=await download('download','corrected.png');
    assert.notEqual(sha(mask),sha(prediction));
    await el('audit').click();
    const history=JSON.parse(await download('export','history.json'));
    assert.equal(history.items.length,1);
    assert.equal(history.items[0].job_id,history.source.job_id);
    assert.equal(history.items[0].decision,'CORRECT');
    assert.equal(history.correction_sha256,sha(mask));
    assert.equal(history.source.mask_sha256,sha(prediction));
    assert.equal(history.source.image_sha256,report.image_sha256);
    console.log('PASS edit on predicted mask, finalized review, exported PNG and history provenance');
    p.once('dialog',d=>d.accept());
    await Promise.all([p.waitForEvent('load'),el('again').click()]);
    await el('choose').waitFor();
    assert(await el('workspace').isHidden());
    await p.setViewportSize({width:390,height:844});
    await el('file').setInputFiles(path.join(out,'input.jpg'));
    await el('workspace').waitFor({timeout:30000});
    assert.equal(await p.evaluate(()=>active.report.image_sha256),sha(fs.readFileSync(path.join(out,'input.jpg'))));
    assert(await p.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
    const jpegJob=await p.evaluate(()=>active.job);
    await shot('mobile');
    await el('audit').click();assert(await el('export').isDisabled());
    await p.reload();damage=true;
    await el('example').click();
    await el('notice').filter({hasText:/SHA-256/}).waitFor({timeout:30000});
    assert(await el('workspace').isHidden());
    damage=false;
    await el('example').click();await el('workspace').waitFor({timeout:30000});
    assert.equal(await el('score').textContent(),'0,0019');
    fs.writeFileSync(path.join(out,'test-jobs.json'),JSON.stringify([jpegJob,await p.evaluate(()=>active.job)]));
    assert.deepEqual(external,[]);assert.deepEqual(errors,[]);
    console.log('PASS reset, JPEG input, narrow layout, corrupt result rejected, sample recovery, zero external requests');
  }finally{await browser.close()}
}
run().catch(e=>{console.error(e);process.exitCode=1});
