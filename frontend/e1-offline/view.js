'use strict';
const $ = id => document.getElementById(id);
const localCPU=!!$('localInput');
const keys = ['terrain_concern','confidence','entropy','calibrated_entropy'];
const titles = ['Mức lưu ý','Độ tin cậy','Entropy','Entropy hiệu chỉnh','Phân đoạn'];
const notes = [
  'Mức lưu ý kết hợp địa hình và độ bất định. Màu sáng hơn biểu thị giá trị cao hơn.',
  'Xác suất lớn nhất sau hiệu chỉnh tại từng điểm ảnh.',
  'Entropy chuẩn hóa trước hiệu chỉnh, dùng để tính điểm ưu tiên đánh giá.',
  'Entropy sau hiệu chỉnh nhiệt độ. Giá trị cao cho biết phân bố dự đoán phân tán hơn.',
  'Màu theo bốn nhóm địa hình. Chọn độ phủ 45% để xem ảnh ghép chuẩn E1.'
];
const classes = ['Đất','Nền đá','Cát','Đá lớn'];
const colors = ['#8b5a2b','#919191','#ebcd87','#be3c3c'];
const warm = ['#191433','#463185','#9b3880','#e5534b','#ff9850','#ffeb93'];
const cool = ['#151632','#313080','#186f97','#24afaa','#84e0ac','#fcf5bc'];
const ctx = $('map').getContext('2d');
let active, layer, x, y, generation=0;
const fmt = (v,n=3) => v.toFixed(n).replace('.',',');
const hash = async bytes => Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');
const bytes = s => Uint8Array.from(atob(s),c=>c.charCodeAt(0));
function requireValid(ok,msg='Dữ liệu không khớp với bộ mẫu E1. Không hiển thị kết quả.'){
  if(!ok) throw new Error(msg);
}
async function pixels(raw){
  const bitmap=await createImageBitmap(new Blob([raw],{type:'image/png'}));
  requireValid(bitmap.width===256 && bitmap.height===256);
  const c=document.createElement('canvas');
  c.width=c.height=256;
  const g=c.getContext('2d');
  g.drawImage(bitmap,0,0);
  bitmap.close();
  return g.getImageData(0,0,256,256).data;
}
async function validate(pack,key){
  if(localCPU){
    const names=['input_resized.png','mask_color.png','mask_ids.png','overlay.png','result.json',
      ...keys.flatMap(k=>[k+'.npy',k+'_preview.png'])];
    requireValid(names.every(n=>Object.hasOwn(pack.assets,n)) && Object.keys(pack.files).length===13);
    requireValid(/^[a-f0-9]{32}$/.test(pack.job_id) && pack.model_version==='segformer-b0-e1-20261201' && pack.status==='SUCCEEDED');
    return decodeAssets(pack,pack,key);
  }
  const response=pack.responses[key];
  const errors={pending:'Mẫu đang xử lý. Chưa có kết quả.',denied:'Không tìm thấy mẫu hoặc bạn không có quyền truy cập.',bad_manifest:'Manifest không khớp mã kiểm tra.'};
  requireValid(response.statusCode===200,errors[key]);
  const result=JSON.parse(response.body);
  requireValid(result.job_id==='1'.repeat(32) && result.model_version==='segformer-b0-e1-20261201' && result.status==='SUCCEEDED' && result.url_ttl_seconds===300);
  return decodeAssets(pack,result);
}
async function decodeAssets(pack,result,inputHash){
  const names=Object.keys(pack.assets);
  requireValid(names.length===13 && Object.keys(result.files).length===13 && names.every(n=>Object.hasOwn(result.files,n)),'Danh sách tệp khác bộ 13 tệp E1.');
  const all={};
  for(const name of names){
    const rec=result.files[name], raw=bytes(pack.assets[name]);
    const mime=name.endsWith('.png')?'image/png':name.endsWith('.npy')?'application/octet-stream':'application/json';
    requireValid(rec.content_type===mime && rec.size_bytes===raw.length && raw.length>0 && raw.length<=52428800);
    const digest=await hash(raw);
    requireValid(digest===rec.sha256,'Nội dung tệp không khớp mã SHA-256.');
    if(!localCPU) requireValid(rec.version_id==='mock-'+digest.slice(0,20),'Sai phiên bản tệp.');
    if(!localCPU) requireValid(rec.url==='https://fixtures.invalid/'+result.job_id+'/'+name+'?versionId='+rec.version_id,'Địa chỉ tệp nằm ngoài bộ mẫu.');
    all[name]=raw;
  }
  const report=JSON.parse(new TextDecoder().decode(all['result.json']));
  requireValid(report.model_version===result.model_version && report.physical_risk_validated===false && Object.keys(report.outputs).length===12);
  if(localCPU){
    requireValid(report.image_sha256===inputHash && report.model_sha256==='fd8c0649b5ac221218245e2920170ce397a12ee365a44e5ff90285ddd1fe2e15');
    requireValid(report.review_required===(report.uncertainty_top10_mean_entropy>=report.review_threshold));
  }
  for(const name of names.filter(n=>n!=='result.json')){
    const meta=report.outputs[name], rec=result.files[name];
    requireValid(meta.bytes===rec.size_bytes && meta.sha256===rec.sha256);
  }
  const maps=keys.map(name=>{
    const a=all[name+'.npy'];
    const header=new TextDecoder().decode(a.subarray(10,128));
    requireValid(a.length===128+65536*4 && a[0]===147 && a[8]===118 && header.includes("'<f4'") && header.includes('(256, 256)') && header.includes('False'));
    const data=new Float32Array(a.buffer,128);
    requireValid(data.every(v=>v>=0 && v<=1));
    return data;
  });
  const [input,mask,ids,overlay]=await Promise.all(['input_resized','mask_color','mask_ids','overlay'].map(k=>pixels(all[k+'.png'])));
  return {input,mask,ids,overlay,maps,report,job:result.job_id,raw:all};
}
function row(label,value,color){
  const div=document.createElement('div'), name=document.createElement('span'), num=document.createElement('strong');
  div.className='row';
  if(color){
    const swatch=document.createElement('i');
    swatch.style.background=color;
    name.append(swatch);
  }
  name.append(label);
  num.textContent=value;
  div.append(name,num);
  return div;
}
function summary(){
  const r=active.report, s=r.uncertainty_top10_mean_entropy, t=r.review_threshold;
  $('flag').textContent=r.review_required?'Cần người đánh giá':'Chưa được ưu tiên';
  $('score').textContent=fmt(s,4);
  $('fill').style.width=s*100+'%';
  $('threshold').style.left=t*100+'%';
  $('reason').textContent='Ngưỡng '+fmt(t,4)+' · Điểm trung bình của 10% điểm ảnh có entropy gốc cao nhất.';
  $('stack').replaceChildren();
  $('classes').replaceChildren();
  classes.forEach((label,i)=>{
    const fraction=r.predicted_pixel_fraction[i];
    const piece=document.createElement('div');
    piece.style.flex=String(fraction);
    piece.style.background=colors[i];
    $('stack').append(piece);
    $('classes').append(row(label,fmt(fraction*100,2)+'%',colors[i]));
  });
}
function probe(){
  const j=y*256+x;
  $('coords').textContent='X '+x+' · Y '+y;
  $('pin').style.left=(x+0.5)/2.56+'%';
  $('pin').style.top=(y+0.5)/2.56+'%';
  $('pixel').replaceChildren(row('Địa hình',classes[active.ids[j*4]]),...active.maps.map((m,i)=>row(titles[i],fmt(m[j]))));
}
function draw(){
  if(!active)return;
  const cut=$('compare').checked?Number($('split').value):0;
  const opacity=Number($('opacity').value);
  $('line').hidden=$('split').hidden=!$('compare').checked;
  $('line').style.left=cut+'%';
  $('leftTag').hidden=cut<28;
  $('rightTag').hidden=cut>(layer===3?45:65);
  $('rightTag').textContent=titles[layer];
  $('percent').textContent=opacity+'%';
  $('description').textContent=notes[layer];
  $('scale').hidden=layer===4;
  const palette=layer===1?cool:warm;
  $('scale').children[1].style.background='linear-gradient(to right,'+palette.join(',')+')';
  const stops=palette.map(hex=>hex.match(/[0-9a-f]{2}/gi).map(v=>parseInt(v,16)));
  const {input,mask,maps,overlay}=active;
  const frame=ctx.createImageData(256,256);
  frame.data.set(input);
  for(let i=0;i<65536;i++){
    if((i%256+0.5)<cut*2.56)continue;
    const pos=layer===4?0:maps[layer][i]*(stops.length-1);
    const a=Math.min(Math.floor(pos),stops.length-2), f=pos-a;
    for(let k=0;k<3;k++){
      const j=i*4+k;
      const value=layer===4?mask[j]:stops[a][k]*(1-f)+stops[a+1][k]*f;
      frame.data[j]=layer===4 && opacity===45?overlay[j]:input[j]+(value-input[j])*opacity/100;
    }
  }
  ctx.putImageData(frame,0,0);
  Array.from($('layers').children).forEach((b,i)=>b.setAttribute('aria-pressed',String(i===layer)));
}
function reset(){
  layer=0; x=161; y=147;
  $('compare').checked=true;
  $('split').value=38;
  $('opacity').value=95;
  draw(); probe();
}
titles.forEach((title,i)=>{
  const button=document.createElement('button');
  button.textContent=title;
  button.onclick=()=>{layer=i;draw()};
  $('layers').append(button);
});
$('reset').onclick=reset;
for(const id of ['compare','split','opacity'])$(id).oninput=draw;
$('map').onclick=e=>{
  const rect=e.target.getBoundingClientRect();
  x=Math.min(255,Math.floor(256*(e.clientX-rect.left)/rect.width));
  y=Math.min(255,Math.floor(256*(e.clientY-rect.top)/rect.height));
  probe();
};
$('map').onkeydown=e=>{
  const step={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowLeft:[-1,0],ArrowRight:[1,0]}[e.key];
  if(!step)return;
  e.preventDefault();
  x=Math.max(0,Math.min(255,x+step[0]));
  y=Math.max(0,Math.min(255,y+step[1]));
  probe();
};
async function show(pack){
  const ticket=++generation;
  active=null;
  hideReview();
  $('workspace').hidden=true;
  ctx.clearRect(0,0,256,256);
  for(const id of ['classes','pixel','score','flag','reason','coords','stack'])$(id).replaceChildren();
  $('notice').hidden=false;
  $('notice').textContent='Đang xác minh bộ mẫu…';
  try{
    const checked=await validate(pack,$('scenario').value);
    if(ticket!==generation)return;
    active=checked;
    summary();reset();
    beginReview();
    $('notice').hidden=true;
    $('workspace').hidden=false;
  }catch(err){
    if(ticket===generation)$('notice').textContent=err.message+' Kết quả đã được ẩn.';
  }
}
if(!localCPU)(async()=>{
  const raw=$('data').textContent;
  requireValid(await hash(new TextEncoder().encode(raw))==='PAYLOAD_SHA');
  const pack=JSON.parse(raw);
  $('scenario').disabled=false;
  $('scenario').onchange=()=>show(pack);
  await show(pack);
})().catch(()=>{$('notice').textContent='Không xác minh được bộ mẫu. Hãy dùng bản HTML nguyên vẹn trên trình duyệt hỗ trợ Web Crypto.'});

