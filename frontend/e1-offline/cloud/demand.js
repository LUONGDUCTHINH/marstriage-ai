// One PKCE session, a fresh single-use analyzer per explicit submission.
async function demand(config) {
  const mock=config.runtime==='REHEARSAL';
  requireValid(location.origin===config.frontendOrigin && !config.claimToken && !config.approvedJob);
  requireValid(mock ? config.apiOrigin==='https://api.invalid' && config.bucketOrigin==='https://objects.invalid' &&
    config.issuerOrigin==='https://login.invalid' : config.runtime==='ON_DEMAND' &&
    /^https:\/\/[a-z0-9]+\.execute-api\.ap-southeast-2\.amazonaws\.com$/.test(config.apiOrigin) &&
    /^https:\/\/marstriage-ai-e1-dev-artifacts-\d{12}\.s3\.ap-southeast-2\.amazonaws\.com$/.test(config.bucketOrigin) &&
    /^https:\/\/marstriage-dev-\d{12}\.auth\.ap-southeast-2\.amazoncognito\.com$/.test(config.issuerOrigin));
  const auth=cognitoSession({...config,controllerReceipt:true});
  const notice=text=>{ $('notice').textContent=text; };
  document.querySelector('.scenario').remove();
  document.querySelector('.intro small').textContent=mock?'MÔ PHỎNG NGOẠI TUYẾN':'AWS · SYDNEY · FARGATE';
  document.querySelector('.system').textContent=mock?'Mô phỏng':'AWS Cloud';
  document.querySelector('footer').textContent='Kết quả nghiên cứu. Không dùng để xác nhận an toàn di chuyển.';
  document.querySelector('#localInput h2').textContent='Tối đa 10 lượt mỗi ngày · 1 ảnh mỗi lượt · 12 phút';
  $('login').textContent=mock?'Đăng nhập mô phỏng':'Đăng nhập AWS Cognito';
  let file, signed=false, busy=false, last=-Infinity;
  function lock(value){
    busy=value;
    $('login').disabled=$('logout').disabled=$('selectImage').disabled=value;
    $('submitJob').disabled=value || !file || !signed;
    document.querySelectorAll('.switch,#localInput a').forEach(el=>el.inert=value);
  }
  async function select(input){
    lock(true);
    file=null; active=null;
    $('workspace').hidden=true;
    $('jobId').textContent=$('fileName').textContent='';
    previewImage($('preview'),null);
    try {
      const prepared=await prepareImage(input);
      file=prepared.file;
      previewImage($('preview'),file);
      $('fileName').textContent=prepared.caption;
      notice(signed?'Bấm Phân tích AI để gửi ảnh.':'Đăng nhập để tiếp tục với ảnh đã chọn.');
    } catch { notice('Ảnh không hợp lệ. Chọn PNG hoặc JPEG.'); }
    finally { lock(false); }
  }
  $('selectImage').hidden=false;
  $('selectImage').onclick=()=>$('image').click();
  $('image').onchange=()=>{if(!busy && $('image').files.length)select($('image').files[0]);};
  $('logout').onclick=()=>auth.logout();
  $('login').onclick=async()=>{
    if(busy)return;
    lock(true);
    try { await auth.login(file?state=>saveDraft(file,state,config):undefined); }
    catch { lock(false); notice('Không thể đăng nhập. Vui lòng kiểm tra lại phiên.'); }
  };
  window.addEventListener('pageshow',e=>{if(e.persisted)location.replace('/aws');});
  notice('Chọn ảnh PNG hoặc JPEG đến 10 MiB. Hạn mức chung đặt lại lúc 0 giờ Việt Nam.');
  if(location.pathname==='/auth/callback'){
    lock(true);
    try {
      const saved=await auth.finish();
      signed=true;
      $('login').hidden=true;
      $('logout').hidden=false;
      if(saved.draft)await select(await restoreDraft(saved,config));
    } catch { notice(signed?'Vui lòng chọn lại ảnh.':'Đăng nhập không thành công.'); }
    finally { lock(false); }
  }
  const pause=ms=>new Promise(resolve=>setTimeout(resolve, mock?5:ms));
  let failure;
  async function send(url,options){
    const api=new URL(url).origin===config.apiOrigin;
    if(api){
      await pause(Math.max(0,last+1150-performance.now()));
      last=performance.now();
    }
    const response=await fetch(url,options);
    if(api && !response.ok){
      const msg=(await response.clone().json().catch(()=>({}))).message;
      if(msg==='Daily quota reached')failure='Đã đủ 10 lượt hôm nay. Hạn mức đặt lại lúc 0 giờ Việt Nam.';
      else if(msg==='Busy or already submitted')failure='Hệ thống đang bận hoặc yêu cầu đã được nhận.';
      else if(response.status===401)failure='Phiên hết hạn. Hãy đăng xuất rồi đăng nhập lại.';
    }
    return response;
  }
  $('submitJob').onclick=async()=>{
    if(busy || !signed || !file)return;
    lock(true);
    failure='';
    const id='e173'+crypto.randomUUID().replaceAll('-','').slice(4);
    $('jobId').textContent='Job '+id;
    try{
      const analyze=awsJob({...config,token:auth.current,send,pause,progress:notice});
      active=await analyze(await file.arrayBuffer(),file.type,id);
      summary(); reset(); $('workspace').hidden=false;
      notice('Đã xác minh 13/13 tệp. Chọn ảnh khác để phân tích tiếp.');
      const list=document.createElement('details'), label=document.createElement('summary');
      label.textContent='Tải kết quả · 13 tệp';
      list.append(label);
      for(const [name,bytes] of Object.entries(active.raw)){
        const button=document.createElement('button');
        button.textContent=name;
        button.onclick=()=>{
          const link=document.createElement('a');
          link.href=URL.createObjectURL(new Blob([bytes]));
          link.download=name; link.click();
          setTimeout(()=>URL.revokeObjectURL(link.href),30000);
        };
        list.append(button);
      }
      $('notice').append(list);
      $('preview').hidden=true;
      $('notice').scrollIntoView({block:'start'});
    }catch{
      notice(failure || 'Chưa xác nhận được kết quả. Giữ mã job để kiểm tra. Không tự gửi lại.');
    }finally{
      file=null; $('image').value=''; lock(false);
    }
  };
}
demand(JSON.parse($('data').textContent)).catch(()=>{
  $('localInput').inert=true;
  $('notice').textContent='Cấu hình Cloud chưa hợp lệ.';
});
