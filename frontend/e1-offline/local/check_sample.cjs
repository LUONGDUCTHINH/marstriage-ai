// Read a single local JPEG on stdin. The test uses the first project validation image.
const {chromium}=require("playwright"),fs=require("fs"),assert=require("assert/strict");
const [url,out]=process.argv.slice(2);
assert(/^http:\/\/127\.0\.0\.1:\d+$/.test(url));
(async()=>{
 const buffer=fs.readFileSync(0);
 const b=await chromium.launch({executablePath:process.env.CHROME_BIN,args:["--disable-background-networking"]});
 try{
 const p=await b.newPage({viewport:{width:1360,height:970},serviceWorkers:"block"});
 await p.route("**/*",r=>r.request().url().startsWith(url+"/")?r.continue():r.abort());
 await p.goto(url);
 await p.locator("#file").setInputFiles({name:"AI4MARS-validation-006.jpg",mimeType:"image/jpeg",buffer});
 await p.locator("#workspace").waitFor({timeout:60000});
 await p.getByRole("button",{name:"Phân đoạn",exact:true}).click();
 await p.locator("#opacity").evaluate(e=>{e.value=45;e.dispatchEvent(new Event("input"))});
 const r=await p.evaluate(()=>active.report);
 assert.equal(r.image_sha256,"5f5488996feb55332e518cccf847432cdc65e644b843b215ac708c304f12756a");
 assert.deepEqual(r.original_size_wh,[1024,1024]);
 await p.screenshot({path:out+"/mars.png",fullPage:true});
 fs.writeFileSync(out+"/validation.json",JSON.stringify(r,null,2));
 console.log("PASS",r.review_required,r.uncertainty_top10_mean_entropy,r.predicted_pixel_fraction);
 }finally{await b.close()}
})()
