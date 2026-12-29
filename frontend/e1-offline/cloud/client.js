async function startCloud(config){
  requireValid(/^[0-9a-f]{32}$/.test(config.approvedJob));
  if(config.runtime==='HOLD'){
    document.querySelector('.scenario').remove();
    document.querySelector('.intro small').textContent='AWS CLOUD / SYDNEY · HOLD';
    $('localInput').inert=true;
    $('notice').textContent='Đã nạp cấu hình Cloud. Đăng nhập và gửi job đang khóa.';
    history.replaceState(null,'','/');
    return;
  }
  requireValid(config.issuerOrigin==='https://login.invalid' && config.apiOrigin==='https://api.invalid' &&
    config.bucketOrigin==='https://objects.invalid' && config.clientId==='offline');
  const auth=cognitoSession(config);
  const notice=text=>{$('notice').textContent=text};
  document.querySelector('.scenario').remove();
  document.querySelector('.intro small').textContent='AWS CLOUD   /   KIỂM THỬ NGOẠI TUYẾN';
  document.querySelector('footer').textContent='Kết quả nghiên cứu trên ảnh tổng hợp. Không dùng để xác nhận an toàn di chuyển.';
  $('login').onclick=async()=>{
    $('login').disabled=true;
    try{await auth.login()}catch{
      notice('Không thể bắt đầu đăng nhập.');
      $('login').disabled=false;
    }
  };
  if(location.pathname==='/auth/callback'){
    $('login').disabled=true;
    notice('Đang xác minh phiên đăng nhập…');
    try{await auth.finish()}catch{
      $('login').disabled=false;
      notice('Phiên đăng nhập không hợp lệ hoặc đã hết hạn. Đăng nhập lại.');
      return;
    }
  }
  if(!auth.token()){
    notice('Đăng nhập để thử phân tích một ảnh. Dịch vụ mô phỏng không yêu cầu mật khẩu.');
    return;
  }
  $('login').hidden=true;
  $('logout').hidden=$('selectImage').hidden=false;
  $('logout').onclick=()=>{
    active=null;
    $('workspace').hidden=true;
    auth.logout();
  };
  notice('Đã đăng nhập · Chọn ảnh vuông PNG hoặc JPEG, tối đa 10 MiB. Gửi trong 15 giây để đủ thời gian theo dõi.');
  const analyze=awsJob({...config,token:auth.token,send:(url,options)=>fetch(url,options),
    pause:ms=>new Promise(resolve=>setTimeout(resolve,ms)),progress:notice});
  let submitted=false;
  $('image').onchange=()=>{
    if(submitted)return;
    const file=$('image').files[0];
    $('submitJob').disabled=!file;
    $('fileName').textContent=file?.name||'';
  };
  $('selectImage').onclick=()=>$('image').click();
  $('submitJob').onclick=async()=>{
    if(submitted)return;
    const file=$('image').files[0];
    $('submitJob').disabled=$('selectImage').disabled=$('logout').disabled=true;
    try{
      requireValid(file && file.size>0 && file.size<=10485760 && ['image/png','image/jpeg'].includes(file.type));
      const buffer=await file.arrayBuffer(), raw=new Uint8Array(buffer);
      requireValid(file.type==='image/png'?[137,80,78,71,13,10,26,10].every((b,i)=>raw[i]===b):
        raw[0]===255 && raw[1]===216 && raw[2]===255);
      const bitmap=await createImageBitmap(file);
      const valid=bitmap.width===bitmap.height && bitmap.width<=4096;
      bitmap.close();
      requireValid(valid);
      if(!auth.token(855000)){
        notice('Phiên còn quá ngắn. Đăng xuất và đăng nhập lại trước khi gửi.');
        return;
      }
      submitted=true;
      const id=config.approvedJob;
      $('jobId').textContent='Job '+id;
      active=await analyze(buffer,file.type,id);
      summary();reset();
      $('workspace').hidden=false;
      notice('Đã xác minh 13/13 tệp · Chỉ xem');
    }catch{
      active=null;
      $('workspace').hidden=true;
      notice(submitted?'Đã dừng theo dõi. Job có thể vẫn chạy. Kiểm tra mã job, không gửi lại.':
        auth.token()?'Ảnh không hợp lệ. Chọn PNG hoặc JPEG vuông, tối đa 4096 px và 10 MiB.':'Phiên hết hạn. Đăng nhập lại.');
    }finally{
      $('logout').disabled=false;
      $('selectImage').disabled=submitted;
      $('image').value='';
    }
  };
}
startCloud(JSON.parse($('data').textContent)).catch(()=>{
  $('localInput').inert=true;
  $('notice').textContent='Không thể mở phiên Cloud tại địa chỉ này.';
});
