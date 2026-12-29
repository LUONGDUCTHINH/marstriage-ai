const {chromium}=require('playwright'), assert=require('node:assert/strict');
(async()=>{
 const browser=await chromium.launch({executablePath:process.env.CHROME_BIN,args:['--disable-background-networking']});
 try {
 const page=await browser.newPage({serviceWorkers:'block'});
 const origin='http://localhost:5173';
 let inferred=0;
 const errors=[];
 page.on('pageerror',e=>errors.push(e.message));
 page.on('response',r=>{if(r.status()>=400)console.log(new URL(r.url()).pathname,r.status())});
 await page.context().route('**/*',r=>{
   if(!r.request().url().startsWith(origin+'/')){errors.push('external');return r.abort()}
   if(r.request().url()===origin+'/infer')inferred++;
   return r.continue();
 });
 page.setDefaultTimeout(8000);
 await page.goto(origin);
 const sample=await page.evaluate(async()=> {
   const canvas=document.createElement('canvas');
   canvas.width=420;canvas.height=288;
   const ctx=canvas.getContext('2d');
   ctx.drawImage(await createImageBitmap(await (await fetch('/sample.png')).blob()),66,0,288,288);
   return canvas.toDataURL('image/jpeg').split(',')[1];
 });
 const input={name:'test.jpg',mimeType:'image/jpeg',buffer:Buffer.from(sample,'base64')};
 const choose=()=>page.setInputFiles('#file',input);
 page.on('dialog',d=>d.accept());
 try{
 await page.setInputFiles('#file',{...input,buffer:Buffer.from('bad')});
 await page.waitForSelector('#notice');
 assert(await page.isHidden('#analyze'));
 await choose();
 await page.waitForSelector('#analyze');
 assert.equal(inferred,0);
 assert.equal(await page.locator('#preview').evaluate(e=>e.naturalWidth),288);
 await page.click('#analyze');
 await page.waitForSelector('#workspace',{timeout:60000});
 assert.equal(inferred,1);
 assert.equal(await page.locator('#layers button').count(),5);
 console.log('Local inference passed');
 await page.click('#again');
 await page.locator('#recent button').first().click();
 await page.waitForSelector('#workspace');
 assert.equal(inferred,1);
 await page.click('#cloudMode');
 await page.click('#sessionButton');
 await page.waitForSelector('#pick');
 await choose();
 await page.click('#analyze');
 await page.waitForSelector('#workspace',{timeout:60000});
 assert.match(await page.textContent('#kind'),/MÔ PHỎNG/);
 assert.equal(await page.locator('#layers button').count(),5);
 await page.goto(origin+'/E1.59.html');
 await page.waitForSelector('#workspace');
 assert.match(await page.textContent('#notice'),/13\/13/);
 assert.deepEqual(errors,[]);
 console.log('PASS history, mock and saved AWS result');
 }catch(e){console.log(errors,await page.textContent('#notice',{timeout:1500}).catch(()=>''));throw e}
 } finally {await browser.close()}
})().catch(e=>{console.error(e);process.exitCode=1});
