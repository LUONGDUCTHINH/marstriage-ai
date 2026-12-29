document.querySelector('.intro small').textContent='SEGFORMER-B0 E1   /   CPU CỤC BỘ';
document.querySelector('.scenario').remove();
document.querySelector('footer').textContent='Dự đoán nghiên cứu trên ảnh 256 × 256. Không dùng để xác nhận an toàn di chuyển.';
$('map').setAttribute('aria-label','Dự đoán E1. Dùng phím mũi tên để chọn điểm ảnh.');
const sessionInfo=$('desk').querySelector('aside section:last-child');
sessionInfo.querySelector('h2').textContent='Lưu trên máy này';
sessionInfo.querySelector('p').textContent='Mỗi lần phân tích nhận một quyết định cuối cùng. Bản nháp chưa xác nhận sẽ mất khi đóng trang.';
sessionInfo.querySelector('p:last-child').textContent='Chọn Ảnh mới / Lịch sử để mở lại kết quả đã lưu.';
$('log').querySelector('p').textContent='Lịch sử của lần phân tích này đã được lưu trên máy. Tải JSON và mask đã chỉnh sửa riêng.';
$('notice').hidden=true;
let busy=false;
function info(text){
  $('notice').textContent=text;
  $('notice').hidden=false;
}
async function runImage(file,isSample=false,saved=null,pending=null){
  if(busy||active||(cloudMode&&!cloud.logged()))return;
  busy=true;
  $('pick').disabled=$('example').disabled=true;
  $('notice').hidden=true;
  $('runtime').inert=$('sessionButton').disabled=true;
  if(!cloudMode)info('Đang kiểm tra ảnh…');
  try{
    if(cloudMode && pending){
      active=await cloud.poll(pending.id,pending.inputHash);
    }else if(cloudMode && saved){
      const {checked,review}=await cloud.open(saved.job_id);
      active=checked;
      if(review)await ledger.restore(review);
    }else if(saved){
      info('Đang mở kết quả đã lưu…');
      const {pack,source,review}=await api('/open',{job_id:saved.job_id});
      requireValid(pack.job_id===saved.job_id);
      active=await validate(pack,source.image_sha256);
      requireValid(source.mask_sha256===active.report.outputs['mask_ids.png'].sha256);
      if(review)await ledger.restore(review);
    }else{
      if(isSample){
        const res=await fetch('/sample.png',{cache:'no-store',redirect:'error'});
        requireValid(res.ok,'Không có ảnh mẫu. Hãy chọn ảnh trên máy.');
        file=await res.blob();
      }
      requireValid(file.size>0 && file.size<=10485760,'Ảnh phải có dữ liệu và không vượt quá 10 MiB.');
      const buffer=await file.arrayBuffer();
      const inputHash=await hash(buffer);
      if(cloudMode){
        active=await cloud.analyze(buffer,inputHash);
      }else{
        info('Đang chạy SegFormer-B0 trên CPU…');
        const res=await fetch('/infer',{method:'POST',body:buffer,cache:'no-store',redirect:'error',
          headers:{'Content-Type':'application/octet-stream','X-E1-Session':$('localInput').dataset.token}});
        const errors={403:'Phiên đã hết hạn. Hãy tải lại trang.',422:'Hãy chọn ảnh PNG hoặc JPEG hợp lệ, vuông, tối đa 4096 × 4096 px.',429:'Máy đang xử lý một ảnh khác. Hãy thử lại sau.'};
        requireValid(res.ok,errors[res.status]||'Không xử lý được ảnh. Hãy kiểm tra cửa sổ Terminal.');
        info('Đang xác minh 13 tệp kết quả…');
        const checked=await validate(await res.json(),inputHash);
        active=checked;
      }
    }
    const r=active.report;
    $('kind').textContent=cloudMode?'AWS CLOUD · MÔ PHỎNG · CPU CỤC BỘ':saved?'LỊCH SỬ · ĐÃ LƯU TRÊN MÁY':isSample?'ẢNH TỔNG HỢP · DỰ ĐOÁN CPU':'ẢNH TRÊN MÁY · DỰ ĐOÁN CPU';
    $('filename').textContent=pending?'Ảnh '+pending.id.slice(0,8):saved?'Ảnh '+saved.job_id.slice(0,8):isSample?'Ảnh thử E1':file.name;
    $('dimensions').textContent=r.original_size_wh.join(' × ')+' px → 256 × 256 px · '+r.model_version;
    summary();reset();beginReview();
    if(saved && current().event)mode('human');
    $('choose').hidden=$('notice').hidden=true;
    $('details').hidden=false;
  }catch(error){
    active=null;
    hideReview();
    $('workspace').hidden=true;
    info(error instanceof TypeError?'Không đọc được kết quả. Kiểm tra máy chủ cục bộ và tải lại trang.':error.message);
  }finally{
    busy=false;
    $('runtime').inert=$('sessionButton').disabled=false;
    $('flow').hidden=$('jobProgress').hidden=true;
    if(cloudMode)cloud.controls();
    else $('pick').disabled=$('example').disabled=false;
    $('file').value='';
  }
}
$('pick').onclick=()=>$('file').click();
$('file').onchange=()=>{if($('file').files.length)runImage($('file').files[0])};
$('example').onclick=()=>runImage(null,true);
$('again').onclick=()=>{if(confirm('Trở về danh sách? Các bản nháp chưa xác nhận sẽ mất.'))location.reload()};
$('prediction').onclick=()=>saveLocal('prediction-'+active.job+'.png',new Blob([active.raw['mask_ids.png']],{type:'image/png'}));
$('report').onclick=()=>saveLocal('report-'+active.job+'.json',new Blob([active.raw['result.json']],{type:'application/json'}));

async function api(path,payload){
  const res=await fetch(path,{method:'POST',cache:'no-store',redirect:'error',
    headers:{'Content-Type':'application/json','X-E1-Session':$('localInput').dataset.token},
    body:JSON.stringify(payload)});
  const errors={400:'Dữ liệu đánh giá không hợp lệ.',403:'Phiên đã hết hạn. Hãy mở lại ứng dụng.',
    404:'Không tìm thấy lần phân tích.',409:'Dữ liệu đã thay đổi hoặc bị lỗi. Hãy mở lại từ Lịch sử để kiểm tra.'};
  demand(res.ok,errors[res.status]||'Không thể xác nhận dữ liệu. Kiểm tra lại lịch sử trên máy.');
  return res.json();
}

// The CPU viewer caches only the current database result. SQLite assigns event time.
function localLedger(){
  let row;
  async function restore({event,correction}){
    requireValid(event.job_id===active.job && event.revision===1 &&
      Object.hasOwn(decisions,event.decision) && !!correction===(event.decision==='CORRECT'));
    const next={id:event.job_id,event,revision:event.revision,status:event.decision};
    if(correction){
      const raw=bytes(correction.png);
      requireValid(await hash(raw)===correction.sha256);
      const rgba=await pixels(raw);
      next.mask=Uint8Array.from({length:65536},(_,i)=>rgba[4*i]);
      requireValid(next.mask.every(v=>v<=3));
      next.png=new Blob([raw],{type:'image/png'});
    }
    row=next;
  }
  return {
    restore,
    register(owner,id){
      if(row?.id!==id)row={id,revision:0,status:active.report.review_required?'PENDING':'NOT_FLAGGED'};
    },
    get:()=>row, list:()=>[row], history:()=>row.event?[row.event]:[]
  };
}

async function saveDecision(p){
  if(busy)return;
  busy=true;
  $('modes').inert=$('details').inert=$('form').inert=true;
  $('feedback').textContent='Đang lưu quyết định…';
  try{
    let mask=null;
    if(p.mask){
      const raw=new Uint8Array(await (await maskPng(p.mask)).arrayBuffer());
      let binary='';
      for(const b of raw)binary+=String.fromCharCode(b);
      mask=btoa(binary);
    }
    const saved=cloudMode?await cloud.submit(selected,p,mask):await api('/review',{...p,job_id:selected,mask});
    requireValid(saved.event.request_id===p.request_id);
    await ledger.restore(saved);
    draft().undo=[];
    mode('human');
  }catch(error){
    $('feedback').textContent=error instanceof TypeError?
      'Chưa rõ đã lưu hay chưa. Thử xác nhận lại hoặc mở lịch sử để kiểm tra.':error.message;
  }finally{
    busy=false;
    $('modes').inert=$('details').inert=$('form').inert=false;
  }
}

async function loadHistory(append=false){
  const list=$('recent');
  const offset=append?list.childElementCount:0;
  $('refreshHistory').disabled=$('more').disabled=true;
  $('archiveStatus').textContent='Đang đọc lịch sử…';
  try{
    const result=cloudMode?await cloud.history():await api('/history',{offset});
    if(!append)list.replaceChildren();
    for(const row of result.items){
      const button=document.createElement('button');
      const name=document.createElement('strong'),time=document.createElement('time'),label=document.createElement('span');
      name.textContent='Ảnh '+row.job_id.slice(0,8);
      time.textContent=new Date(row.created_at).toLocaleString('vi-VN');
      label.textContent=({APPROVED:'Đã duyệt',REJECTED:'Đã từ chối',CORRECTED:'Đã chỉnh sửa',
        NOT_FLAGGED:'Đánh giá tùy chọn',PENDING:'Cần đánh giá'})[row.status];
      if(row.preview){
        const thumb=document.createElement('img');
        thumb.src='data:image/jpeg;base64,'+row.preview;
        thumb.alt='';
        button.append(thumb);
      }
      button.append(name,time,label);
      button.dataset.job=row.job_id;
      button.onclick=()=>runImage(null,false,row);
      list.append(button);
    }
    $('more').hidden=!result.more;
    $('archiveStatus').textContent=list.childElementCount?'Chọn kết quả để mở lại mà không chạy lại mô hình.':cloudMode?'Chưa có kết quả trong phiên thử.':'Chưa có kết quả nào trên máy.';
  }catch(error){
    if(cloudMode){info(error.message);return}
    $('archiveStatus').textContent='Không đọc được lịch sử. Kiểm tra lại máy chủ cục bộ.';
  }finally{
    $('refreshHistory').disabled=$('more').disabled=false;
  }
}
$('refreshHistory').onclick=()=>loadHistory();
$('more').onclick=()=>loadHistory(true);

document.querySelector('.intro').append($('runtime'));
document.querySelector('.system').innerHTML='<i></i>Trên máy <b>AWS HOLD</b>';
function switchMode(mock){
  if(busy||mock===cloudMode)return;
  if(active&&!confirm('Đổi chế độ? Bản nháp chưa xác nhận sẽ mất.'))return;
  sessionStorage.setItem('e1.mode',mock?'mock':'local');
  location.reload();
}
$('localMode').onclick=()=>switchMode(false);
$('cloudMode').onclick=()=>switchMode(true);
if(cloudMode){
  $('localMode').setAttribute('aria-pressed','false');
  $('cloudMode').setAttribute('aria-pressed','true');
  document.querySelector('.intro small').textContent='SEGFORMER-B0 E1   /   AWS MÔ PHỎNG';
  $('cloudBar').hidden=false;
  $('sessionButton').onclick=cloud.session;
  $('storageHint').textContent='CPU xử lý ảnh trên máy. Phiên thử giữ tối đa 8 ảnh trong 30 phút hoặc đến khi đăng xuất hay tắt máy chủ.';
  $('archive').querySelector('h2').textContent='Lịch sử phiên thử';
  sessionInfo.querySelector('h2').textContent='Phiên thử trên máy';
  sessionInfo.querySelector('p:last-child').textContent='Xuất kết quả trước khi kết thúc phiên thử.';
  $('log').querySelector('p').textContent='Lịch sử mô phỏng chỉ tồn tại trong phiên thử. Hãy tải JSON và mask trước khi đăng xuất.';
  cloud.controls();
  if(cloud.logged()){
    const pending=cloud.pending();
    if(pending)runImage(null,false,null,pending).then(()=>{if(!active&&cloud.logged())loadHistory()});
    else loadHistory();
  }
}else loadHistory();
