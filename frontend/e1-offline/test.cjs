const {chromium}=require('playwright');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const path=require('node:path');
const {pathToFileURL}=require('node:url');
async function main(){
 const file=path.resolve(process.argv[2]), dir=path.dirname(file);
 const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,headless:true,args:['--disable-background-networking']});
 try{
 const urls=[],errors=[];
 for(const [width,height] of [[1360,950],[390,844],[320,640]]){
 const page=await browser.newPage({viewport:{width,height},offline:true,serviceWorkers:'block',hasTouch:width<500});
 page.setDefaultTimeout(3500);
 page.on('pageerror',e=>errors.push(e.message));
 page.on('console',msg=>{if(msg.type()==='error')console.log(msg.text().slice(0,180))});
 await page.route('**/*',r=>{
   if(r.request().url()===pathToFileURL(file).href)return r.continue();
   urls.push(r.request().url());return r.abort();
 });
 await page.goto(pathToFileURL(file).href);
 const el=id=>page.locator('#'+id);
 await el('workspace').waitFor();
 assert.equal(await el('score').textContent(),'0,5294');
 assert.equal(await page.locator('#classes .row').count(),4);
 assert(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth));
 await page.screenshot({path:path.join(dir,'viewer-'+width+'.png'),fullPage:true});
 const image=()=>el('map').evaluate(c=>c.toDataURL());
 const initial=await image();
 const snapshots=new Set();
 for(const btn of await page.locator('#layers button').all()){
   await btn.click();snapshots.add(await image());
   assert.equal(await btn.getAttribute('aria-pressed'),'true');
 }
 assert.equal(snapshots.size,5);
 await el('compare').uncheck();
 assert(await el('split').isHidden());
 await el('opacity').press('Home');
 const original=await image();
 await el('opacity').press('End');
 assert.notEqual(await image(),original);
 await el('opacity').evaluate(e=>{e.value=45;e.dispatchEvent(new Event('input'))});
 assert(await el('map').evaluate(c=>{const a=c.getContext('2d').getImageData(0,0,256,256).data;return a.every((v,i)=>v===active.overlay[i])}));
 await el('reset').click();
 assert.equal(await image(),initial);
 await el('split').press('End');
 assert.equal(await image(),original);
 await el('reset').click();
 const box=await el('map').boundingBox();
 if(width>500){
   await page.mouse.move(box.x+box.width*.38,box.y+box.height*.5);
   await page.mouse.down();await page.mouse.move(box.x+.7*box.width,box.y+box.height*.5,{steps:6});await page.mouse.up();
   assert(Number(await el('split').inputValue())>60);
 }
 await el('map')[width<500?'tap':'click']({position:{x:20,y:20}});
 const before=await el('coords').textContent();
 assert.notEqual(before,'X 161 · Y 147');
 await el('map').press('ArrowRight');
 assert.notEqual(before,await el('coords').textContent());
 for(const option of (await page.locator('option').all()).slice(1)){
   await el('scenario').selectOption(await option.getAttribute('value'));
   await page.getByText(/Kết quả đã được ẩn/).waitFor();
   assert(await el('workspace').isHidden());
   assert.equal(await el('pixel').textContent(),'');
   assert(await el('map').evaluate(c=>!c.getContext('2d').getImageData(0,0,256,256).data.some(Boolean)));
   await el('scenario').selectOption('success');
   await el('workspace').waitFor();
 }
 await page.evaluate(()=>{for(const key of ['pending','success','denied']){const s=document.querySelector('#scenario');s.value=key;s.dispatchEvent(new Event('change'))}});
 await page.waitForTimeout(150);
 assert(await el('workspace').isHidden());
 assert.match(await el('notice').textContent(),/quyền/);
 await require('./review-test.cjs')(page,width,dir);
 console.log('PASS',width,height,'layers, comparison, opacity, probe, reset, 10 scenarios, race');
 await page.close();
 }
 const tampered=await browser.newPage({offline:true,serviceWorkers:'block'});
 const html=fs.readFileSync(file,'utf8');
 const modified=html.replace('"assets":{"','"assets":{"bad-');
 assert.notEqual(modified,html);
 await tampered.route('**/*',r=>r.request().url()===pathToFileURL(file).href
   ? r.fulfill({contentType:'text/html',body:modified})
   : (urls.push(r.request().url()),r.abort()));
 await tampered.goto(pathToFileURL(file).href);
 await tampered.getByText(/Không xác minh được bộ mẫu/).waitFor({timeout:3000});
 assert(await tampered.locator('#workspace').isHidden());
 assert(await tampered.locator('#scenario').isDisabled());
 await tampered.close();
 console.log('PASS modified embedded data blocked');
 assert.deepEqual(errors,[]);assert.deepEqual(urls,[]);
 console.log('PASS no page errors or external requests');
 }finally{await browser.close()}
}
main().catch(e=>{console.error(e);process.exitCode=1})
