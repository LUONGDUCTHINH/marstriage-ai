const assert=require('node:assert/strict');
const path=require('node:path');
const fs=require('node:fs');
module.exports=async function testReview(page,width,dir) {
  const el=id=>page.locator('#'+id);
  const choose=a=>page.locator('[data-action='+a+']').click();
  const job=i=>page.locator('#jobs button').nth(i).click();
  const commit=async()=>{await el('submit').click();await el('confirm').click()};
  async function download(id,name){
    const wait=page.waitForEvent('download');
    await el(id).click();
    await (await wait).saveAs(path.join(dir,name));
  }
  await el('scenario').selectOption('success');await el('workspace').waitFor();
  await el('audit').click();assert(await el('export').isDisabled());
  await el('human').click();
  assert.equal(await el('count').textContent(),'3');
  assert(await el('editMap').evaluate(c=>c.getContext('2d').getImageData(0,0,256,256).data.every((v,i)=>v===active.mask[i])));
  await choose('APPROVE');await el('submit').click();await el('cancel').click();
  await commit();
  assert(await el('form').isHidden());
  await job(1);await choose('REJECT');await el('comment').fill('  ');await el('submit').click();
  assert.match(await el('feedback').textContent(),/lý do/);
  await el('comment').fill('x'.repeat(2001));await el('submit').click();
  assert.match(await el('feedback').textContent(),/2.000/);
  await el('comment').fill('<img src=x onerror=alert(1)>');await commit();
  await job(2);await choose('CORRECT');await el('comment').fill('Kiểm tra vùng đá ở phía trên.');
  await el('submit').click();assert.match(await el('feedback').textContent(),/tô vùng/);
  await el('editMap').press('ArrowRight');await el('editMap').press('Space');
  assert.notEqual(await el('diff').textContent(),'0 px thay đổi');
  await el('undo').click();assert.equal(await el('diff').textContent(),'0 px thay đổi');
  await el('editMap').scrollIntoViewIfNeeded();
  if(width===1360){
    const b=await el('editMap').boundingBox();
    await page.mouse.move(b.x+60,b.y+80);await page.mouse.down();
    await page.mouse.move(b.x+160,b.y+96,{steps:10});await page.mouse.up();
  }else await el('editMap').tap({position:{x:60,y:80}});
  const diff=await el('diff').textContent();
  assert(parseInt(diff)>0);
  await el('original').check();await el('original').uncheck();
  await job(0);await job(2);assert.equal(await el('diff').textContent(),diff);
  assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
  await page.screenshot({path:path.join(dir,'correction-'+width+'.png'),fullPage:true});
  await commit();
  assert.equal(await el('count').textContent(),'0');
  assert(await el('form').isHidden());
  await download('download','mask-'+width+'.png');
  await el('audit').click();
  assert.equal(await page.locator('#events article').count(),3);
  assert.equal(await page.locator('#events img').count(),0);
  await download('export','history-'+width+'.json');
  const {items}=JSON.parse(fs.readFileSync(path.join(dir,'history-'+width+'.json')));
  assert.deepEqual(items.map(x=>x.decision),['APPROVE','REJECT','CORRECT']);
  assert.deepEqual(items.map(x=>x.correction_available),[false,false,true]);
  assert(items.every(x=>x.revision===1 && /^[a-f0-9]{32}$/.test(x.request_id) && !('owner' in x) && !('mask' in x)));
  await page.locator('#events button').first().click();
  assert.equal(await el('diff').textContent(),diff);
  assert(await page.evaluate(()=>{
    const id=jobs[2],r=current(),e=r.event,req={request_id:e.request_id,expected_revision:0,decision:e.decision,comment:e.comment,mask:r.mask};
    const denied=fn=>{try{fn();return false}catch{return true}};
    const other='9'.repeat(32);
    ledger.register('foreign',other);
    const foreignReq={request_id:'0'.repeat(32),expected_revision:1,decision:'APPROVE',comment:''};
    return ledger.submit(reviewer,id,req)===e &&
      denied(()=>ledger.submit(reviewer,id,{...req,comment:'other'})) &&
      denied(()=>ledger.submit(reviewer,id,{...req,request_id:'a'.repeat(32)})) &&
      denied(()=>ledger.get('foreign',id)) && denied(()=>ledger.submit('foreign',id,req)) &&
      denied(()=>ledger.submit('foreign',other,foreignReq)) &&
      denied(()=>ledger.submit('foreign',other,{...req,mask:new Uint8Array(65536).fill(4)})) &&
      denied(()=>ledger.submit('foreign',other,{...req,mask:new Uint8Array(5)})) &&
      ledger.history('foreign').length===0 && ledger.history(reviewer).length===3 &&
      ledger.list(reviewer).length===3;
  }));
  await el('scenario').selectOption('denied');assert(await el('desk').isHidden());
  await el('scenario').selectOption('success');await el('workspace').waitFor();
  await el('human').click();assert.equal(await el('count').textContent(),'0');
  console.log('PASS review',width,'three decisions, undo, PNG, JSON, owner, revision, replay, invalid masks');
}
