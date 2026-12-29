// Synthetic owner and jobs. No trusted authentication or durable storage.
const reviewer = 'demo';
const decisions = {APPROVE:'Đã duyệt', REJECT:'Đã từ chối', CORRECT:'Đã chỉnh sửa'};
const demand = (test, message) => { if(!test) throw new Error(message); };
const ledger = localCPU ? localLedger() : (() => {
  const records = new Map(), events = [];
  function register(owner,id) {
    demand(!records.has(id),'Mã mẫu trùng.');
    records.set(id,{owner,id,revision:0,status:localCPU && !active.report.review_required?'NOT_FLAGGED':'PENDING'});
  }
  function owned(owner,id) {
    const row = records.get(id);
    demand(row && row.owner===owner,'Không tìm thấy mẫu.');
    return row;
  }
  function snapshot(row) {
    const {owner,...data}=row;
    return {...data, mask:row.mask?.slice()};
  }
  function submit(owner,id,r) {
    const row=owned(owner,id);
    const {request_id,expected_revision,decision,comment,mask}=r;
    demand(typeof request_id==='string' && /^[0-9a-f]{32}$/.test(request_id),'Mã yêu cầu không hợp lệ.');
    demand(Number.isSafeInteger(expected_revision) && expected_revision>=0,'Sai phiên bản.');
    demand(Object.hasOwn(decisions,decision) && typeof decision==='string','Chọn quyết định.');
    demand(typeof comment==='string' && [...comment].length<=2000,'Tối đa 2.000 ký tự.');
    demand(decision==='APPROVE'||comment.trim(),'Cần nhập lý do.');
    if(decision==='CORRECT'){
      demand(mask instanceof Uint8Array && mask.length===65536 && mask.every(v=>v<=3),'Mask không hợp lệ.');
    }else demand(mask===undefined,'Chỉ gửi mask khi chỉnh sửa.');
    if(row.event?.request_id===request_id){
      const e=row.event;
      demand(e.revision===expected_revision+1 && decision===e.decision && comment===e.comment &&
        (!mask || mask.every((v,i)=>v===row.mask[i])),'Mã yêu cầu đã được dùng.');
      return e;
    }
    demand(['PENDING','NOT_FLAGGED'].includes(row.status) && expected_revision===row.revision,'Mẫu đã khóa hoặc phiên bản đã thay đổi.');
    const event=Object.freeze({job_id:id, request_id,revision:expected_revision+1,decision,comment,
      created_at:new Date().toISOString(),correction_available:!!mask});
    Object.assign(row,{event,revision:event.revision,status:{APPROVE:'APPROVED',REJECT:'REJECTED',CORRECT:'CORRECTED'}[decision],mask:mask?.slice()});
    events.push(event);
    return event;
  }
  return {register,submit,get:(owner,id)=>snapshot(owned(owner,id)),
    list:owner=>[...records.values()].filter(r=>r.owner===owner).map(snapshot),
    history:owner=>events.filter(e=>records.get(e.job_id).owner===owner)};
})();

// Canvas exports RGBA. Encode scanlines explicitly for the RC1 grayscale PNG contract.
function chunk(tag,data){
  const out=new Uint8Array(data.length+12), view=new DataView(out.buffer);
  view.setUint32(0,data.length);
  out.set(new TextEncoder().encode(tag),4);
  out.set(data,8);
  let crc=0xffffffff;
  for(const byte of out.subarray(4,-4)){
    crc^=byte;
    for(let i=0;i<8;i++) crc=(crc>>>1)^((crc&1)?0xedb88320:0);
  }
  view.setUint32(out.length-4,~crc);
  return out;
}
async function maskPng(ids){
  demand(ids instanceof Uint8Array && ids.length===65536 && ids.every(v=>v<=3),'Mask không hợp lệ.');
  const scan=new Uint8Array(257*256);
  for(let y=0;y<256;y++)scan.set(ids.subarray(y*256,y*256+256),y*257+1);
  const deflated=new Blob([scan]).stream().pipeThrough(new CompressionStream('deflate'));
  const data=new Uint8Array(await new Response(deflated).arrayBuffer());
  const blob=new Blob([Uint8Array.of(137,80,78,71,13,10,26,10),
    chunk('IHDR',Uint8Array.of(0,0,1,0,0,0,1,0,8,0,0,0,0)),
    chunk('IDAT',data),chunk('IEND',new Uint8Array())],{type:'image/png'});
  demand(blob.size<=1048576,'Mask quá lớn.');
  return blob;
}
function saveLocal(name,blob){
  const a=document.createElement('a');
  a.href=URL.createObjectURL(blob);
  a.download=name;
  a.click();
  setTimeout(()=>URL.revokeObjectURL(a.href),30000);
}

const jobs=localCPU?[]:[1,2,3].map(i=>String(i).repeat(32));
const drafts=new Map();
let selected=jobs[0],baseMask,brush=3,proposal=null,stroke=null;
let cursor=[128,128];
const edit=$('editMap'), paint=edit.getContext('2d');
const rgb=colors.map(hex=>hex.slice(1).match(/../g).map(v=>parseInt(v,16)));
const current=()=>ledger.get(reviewer,selected);
const draft=()=>drafts.get(selected);
const title=id=>localCPU?'Ảnh '+id.slice(0,6):'Mẫu 0'+(jobs.indexOf(id)+1);
const status=r=>r.event?decisions[r.event.decision]:r.status==='NOT_FLAGGED'?'Đánh giá tùy chọn':'Chờ đánh giá';

function hideReview(){
  stroke=proposal=null;
  for(const id of ['modes','desk','log'])$(id).hidden=true;
  paint.clearRect(0,0,256,256);
  $('comment').value='';
  $('events').replaceChildren();
}
function beginReview(){
  if(!baseMask){
    if(localCPU){jobs.push(active.job);selected=active.job}
    baseMask=Uint8Array.from({length:65536},(_,i)=>active.ids[i*4]);
    for(const id of jobs){
      ledger.register(reviewer,id);
      drafts.set(id,{mask:baseMask.slice(),undo:[],decision:'',comment:''});
    }
  }
  $('modes').hidden=false;
  mode('analysis');
}
function mode(tab){
  if(!active)return;
  stroke=proposal=null;
  for(const id of ['analysis','human','audit'])$(id).setAttribute('aria-pressed',String(id===tab));
  $('workspace').hidden=tab!=='analysis';
  $('desk').hidden=tab!=='human';
  $('log').hidden=tab!=='audit';
  $('count').textContent=ledger.list(reviewer).filter(r=>r.status==='PENDING').length;
  if(tab==='human')renderJob();
  if(tab==='audit')renderLog();
}
for(const id of ['analysis','human','audit'])$(id).onclick=()=>mode(id);

function renderJob(){
  const item=current(), d=draft();
  $('jobs').replaceChildren();
  for(const r of ledger.list(reviewer)){
    const b=document.createElement('button');
    b.textContent=title(r.id)+' · '+status(r);
    b.setAttribute('aria-pressed',String(selected===r.id));
    b.onclick=()=>{selected=r.id;mode('human')};
    $('jobs').append(b);
  }
  $('jobTitle').textContent=title(selected)+' · Phân đoạn';
  $('revision').textContent='v'+item.revision;
  $('state').textContent=status(item);
  $('form').hidden=!!item.event;
  $('closed').hidden=!item.event;
  $('download').hidden=!item.mask;
  $('finalMessage').textContent=item.event?'Đã khóa · '+(item.event.comment||'Không có ghi chú'):'';
  $('comment').value=d.comment;
  $('original').checked=false;
  $('feedback').textContent='';
  controls();
}
function controls(){
  const d=draft(),locked=!!current().event;
  const editing=!locked && d.decision==='CORRECT' && !proposal;
  $('brushTools').hidden=!editing;
  $('commentLabel').textContent=['REJECT','CORRECT'].includes(d.decision)?'Lý do bắt buộc':'Ghi chú (tùy chọn)';
  $('confirmation').hidden=!proposal;
  $('submit').hidden=!!proposal;
  $('comment').disabled=!!proposal;
  for(const b of $('choices').children){
    b.disabled=!!proposal;
    b.setAttribute('aria-pressed',String(b.dataset.action===d.decision));
  }
  edit.classList.toggle('paint',editing && !$('original').checked);
  $('brushSize').textContent=$('radius').value+' px';
  for(const [i,b] of Array.from($('palette').children).entries())b.setAttribute('aria-pressed',String(i===brush));
  drawEdit();
}
function drawEdit(){
  const d=draft(), item=current();
  const mask=item.mask||(!item.event && d.decision==='CORRECT'?d.mask:baseMask);
  const frame=paint.createImageData(256,256);
  let changes=0;
  for(let i=0;i<mask.length;i++){
    if(mask[i]!==baseMask[i])changes++;
    const c=rgb[$('original').checked?baseMask[i]:mask[i]];
    frame.data.set(c,i*4);frame.data[i*4+3]=255;
  }
  paint.putImageData(frame,0,0);
  if(document.activeElement===edit && edit.classList.contains('paint')){
    paint.beginPath();paint.arc(...cursor,Number($('radius').value),0,2*Math.PI);
    paint.strokeStyle='white';paint.stroke();
  }
  $('diff').textContent=changes+' px thay đổi';
  $('undo').disabled=!d.undo.length;
  return changes;
}
classes.forEach((name,i)=>{
  const b=document.createElement('button'),swatch=document.createElement('i');
  swatch.style.background=colors[i];
  b.append(swatch,name);b.onclick=()=>{brush=i;controls()};
  $('palette').append(b);
});
for(const b of $('choices').children)b.onclick=()=>{
  draft().decision=b.dataset.action;
  $('feedback').textContent='';
  $('original').checked=false;
  controls();
};
$('original').onchange=controls;
$('radius').oninput=controls;
$('comment').oninput=()=>{draft().comment=$('comment').value};
$('undo').onclick=()=>{const d=draft();if(d.undo.length)d.mask=d.undo.pop();controls()};
function remember(){
  const d=draft();
  d.undo.push(d.mask.slice());
  if(d.undo.length>30)d.undo.shift();
}
function dab(x,y){
  const r=Number($('radius').value), mask=draft().mask;
  for(let j=Math.max(0,y-r);j<=Math.min(255,y+r);j++){
    for(let i=Math.max(0,x-r);i<=Math.min(255,x+r);i++)
      if((i-x)**2+(j-y)**2<=r*r)mask[j*256+i]=brush;
  }
}
const clamp=v=>Math.max(0,Math.min(255,v));
function move(e){
  const rect=edit.getBoundingClientRect();
  const x=clamp(Math.floor((e.clientX-rect.left)*256/rect.width));
  const y=clamp(Math.floor((e.clientY-rect.top)*256/rect.height));
  const [u,v]=stroke.last||[x,y],steps=Math.max(1,Math.abs(x-u),Math.abs(y-v));
  for(let i=1;i<=steps;i++)dab(Math.round(u+(x-u)*i/steps),Math.round(v+(y-v)*i/steps));
  cursor=stroke.last=[x,y];drawEdit();
}
edit.onpointerdown=e=>{
  if(!edit.classList.contains('paint')||stroke||e.button!==0)return;
  edit.focus({preventScroll:true});edit.setPointerCapture(e.pointerId);
  stroke={id:e.pointerId};remember();move(e);
};
edit.onpointermove=e=>{if(stroke?.id===e.pointerId)move(e)};
edit.onlostpointercapture=edit.onpointercancel=edit.onpointerup=e=>{
  if(stroke?.id===e.pointerId)stroke=null;
};
edit.onblur=()=>{if(active)drawEdit()};
edit.onkeydown=e=>{
  if(!edit.classList.contains('paint'))return;
  const step={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key];
  if(e.key===' '){remember();dab(...cursor)}
  else if(step)cursor=cursor.map((v,i)=>clamp(v+step[i]));
  else return;
  e.preventDefault();drawEdit();
};
$('submit').onclick=()=>{
  const d=draft();
  try{
    demand(!!d.decision,'Hãy chọn quyết định.');
    demand([...d.comment].length<=2000,'Tối đa 2.000 ký tự.');
    demand(d.decision==='APPROVE'||d.comment.trim(),'Cần nhập lý do.');
    const correct=d.decision==='CORRECT';
    if(correct)demand(drawEdit()>0,'Hãy tô vùng cần thay đổi.');
    stroke=null;
    $('original').checked=false;
    proposal={decision:d.decision,comment:d.comment,mask:correct?d.mask.slice():undefined,
      expected_revision:current().revision,request_id:crypto.randomUUID().replaceAll('-','')};
    $('feedback').textContent='';
    $('confirmText').textContent=title(selected)+' · '+decisions[d.decision]+
      (correct?' · '+$('diff').textContent:'')+(localCPU && !cloudMode?'\nLưu vào SQLite và khóa quyết định cho lần phân tích này.':'\nXác nhận sẽ khóa lượt này trong phiên.');
    controls();
  }catch(e){$('feedback').textContent=e.message}
};
$('cancel').onclick=()=>{proposal=null;controls()};
$('confirm').onclick=()=>{
  if(!proposal||!active)return;
  try{
    if(localCPU)return saveDecision(proposal);
    ledger.submit(reviewer,selected,proposal);
    draft().undo=[];
    mode('human');
  }catch(e){$('feedback').textContent=e.message}
};
$('download').onclick=async()=>{
  const id=selected,mask=current().mask;
  if(localCPU && mask)return saveLocal('corrected-'+id+'.png',current().png);
  if(mask)saveLocal('synthetic-'+id+'.png',await maskPng(mask));
};
function renderLog(){
  const events=ledger.history(reviewer);
  $('export').disabled=!events.length;
  $('events').replaceChildren();
  if(!events.length)$('events').textContent=localCPU?'Chưa có quyết định cho kết quả này.':'Chưa có quyết định nào trong phiên.';
  for(const e of events.reverse()){
    const article=document.createElement('article'),h=document.createElement('h2'),
      p=document.createElement('p'),meta=document.createElement('code'),go=document.createElement('button');
    h.textContent=title(e.job_id)+' · '+decisions[e.decision]+' · v'+e.revision;
    meta.textContent=e.created_at+' · '+e.request_id;
    p.textContent=e.comment||'Không có ghi chú';
    go.textContent=e.correction_available?'Xem bản chỉnh sửa':'Xem mẫu';
    go.onclick=()=>{selected=e.job_id;mode('human')};
    article.append(h,meta,p,go);
    $('events').append(article);
  }
}
$('export').onclick=async()=>{
  const record={items:ledger.history(reviewer)};
  if(localCPU){
    const r=active.report;
    record.source={job_id:active.job,model_version:r.model_version,model_sha256:r.model_sha256,
      image_sha256:r.image_sha256,mask_sha256:r.outputs['mask_ids.png'].sha256,review_required:r.review_required};
    if(current().mask)record.correction_sha256=await hash(await current().png.arrayBuffer());
  }
  saveLocal(localCPU?'history-'+active.job+'.json':'synthetic-history.json',new Blob([JSON.stringify(record,null,2)],{type:'application/json'}));
};
