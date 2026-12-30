// The only transport available in this build is the loopback simulator.
const cloudMode=!document.getElementById('evidence') && sessionStorage.getItem('e1.mode')==='mock';
const cloud=(()=>{
  const jobs='/mock/web/jobs';
  const tokenKey='e1.mock.session';
  const pendingKey='e1.mock.pending';
  let token=sessionStorage.getItem(tokenKey);
  const errors={
    400:'Yêu cầu không hợp lệ hoặc sai mã kiểm tra.',
    401:'Phiên mô phỏng đã hết hạn. Hãy đăng nhập thử lại.',
    403:'Không có quyền truy cập hoặc liên kết đã hết hạn.',
    404:'Không tìm thấy kết quả trong phiên thử.',
    409:'Kết quả hoặc đánh giá đã thay đổi. Hãy mở lại lịch sử.',
    412:'Ảnh đã có trong phiên. Không ghi đè.',
    422:'Hãy chọn ảnh PNG hoặc JPEG hợp lệ.',
    429:'Máy đang bận hoặc phiên đã đầy. Mỗi phiên thử tối đa 8 ảnh.'
  };
  const idOK=id=>/^[a-f0-9]{32}$/.test(id);
  function controls(){
    $('identity').textContent=token?'Người đánh giá · Phiên thử':'Phiên thử Cognito';
    $('sessionButton').textContent=token?'Đăng xuất':'Đăng nhập thử';
    $('pick').disabled=$('example').disabled=busy||!token;
    $('archive').hidden=!token;
    $('choose').classList.toggle('locked',!token);
    $('choose').querySelector('h2').textContent=token?'Chọn ảnh để phân tích':'Thử quy trình xử lý trên AWS';
    $('choose').querySelector('p').textContent=token?'Ảnh vuông PNG hoặc JPEG · Tối đa 10 MiB và 4096 × 4096 px':'Bấm Đăng nhập thử để bắt đầu. Không cần tài khoản hoặc mật khẩu AWS.';
    if(!token)$('recent').replaceChildren();
  }
  function forget(){
    token=null;
    sessionStorage.removeItem(tokenKey);
    sessionStorage.removeItem(pendingKey);
    controls();
  }
  async function request(path,method='GET',data=null,extra={}){
    requireValid(/^\/mock\/(web\/|login$|logout$|objects\/|upload\/)/.test(path));
    const headers={'X-E1-Session':$('localInput').dataset.token,...extra};
    if(token)headers.Authorization='Bearer '+token;
    let body=data;
    if(method==='POST'){
      headers['Content-Type']='application/json';
      body=JSON.stringify(data||{});
    }
    const res=await fetch(path,{method,headers,body,redirect:'error',cache:'no-store',credentials:'omit',
      signal:AbortSignal.timeout(30000)});
    if(res.status===401)forget();
    requireValid(res.ok,errors[res.status]||'Lỗi API mô phỏng. Kiểm tra lại lịch sử trước khi thử lại.');
    return res;
  }
  const json=async(...args)=>(await request(...args)).json();
  async function session(){
    if(busy)return;
    if(token && !confirm('Đăng xuất sẽ xóa ảnh và lịch sử mô phỏng của phiên này.'))return;
    $('sessionButton').disabled=true;
    try{
      if(token){
        await json('/mock/logout','POST');
        forget();
      }else{
        const login=await json('/mock/login','POST');
        requireValid(login.token_type==='Bearer' && /^[0-9a-f]{64}$/.test(login.access_token)
          && login.scope==='marstriage-api/jobs.access');
        token=login.access_token;
        sessionStorage.setItem(tokenKey,token);
      }
      location.reload();
    }catch(e){info(e.message)}
    finally{$('sessionButton').disabled=false}
  }
  function progress(stage,message){
    $('flow').hidden=$('jobProgress').hidden=false;
    Array.from($('flow').children).forEach((node,i)=>{
      node.className=i<stage?'done':i===stage?'running':'';
    });
    $('jobProgress').textContent=message;
  }
  async function object(ref){
    requireValid(/^\/mock\/objects\/[a-f0-9]{48}$/.test(ref.url),'Liên kết nằm ngoài môi trường mô phỏng.');
    const res=await request(ref.url);
    const raw=new Uint8Array(await res.arrayBuffer());
    requireValid(raw.length===ref.size_bytes && await hash(raw)===ref.sha256,'Nội dung tệp không khớp mã SHA-256.');
    let s='';
    for(let i=0;i<raw.length;i+=8192)s+=String.fromCharCode(...raw.subarray(i,i+8192));
    return btoa(s);
  }
  async function results(id,inputHash){
    progress(3,'Đang kiểm tra phiên bản và mã SHA-256…');
    const pack=await json(jobs+'/'+id+'/results');
    requireValid(pack.status==='SUCCEEDED' && pack.job_id===id && pack.url_ttl_seconds===300 &&
      Object.keys(pack.files).length===13,'Thiếu tệp hoặc sai mã yêu cầu E1.');
    pack.assets={};
    for(const [name,ref] of Object.entries(pack.files)){
      requireValid(ref.version_id==='mock-'+ref.sha256 && ref.size_bytes>0 && ref.size_bytes<=52428800);
      pack.assets[name]=await object(ref);
    }
    const verified=await validate(pack,inputHash);
    const state=await json(jobs+'/'+id+'/review');
    requireValid(state.job_id===id && state.model_version===verified.report.model_version &&
      state.review_required===verified.report.review_required);
    return verified;
  }
  async function analyze(buffer,inputHash){
    const id=crypto.randomUUID().replaceAll('-','');
    const mime=new Uint8Array(buffer)[0]===137?'image/png':'image/jpeg';
    progress(0,'Đang tạo yêu cầu mô phỏng…');
    const created=await json(jobs,'POST',{request_id:id,content_type:mime,size_bytes:buffer.byteLength,sha256:inputHash});
    const u=created.upload;
    requireValid(created.job_id===id && created.status==='UPLOAD_PENDING' && u.method==='PUT' &&
      u.url==='/mock/upload/'+id && u.expires_in_seconds===600);
    const h=u.headers;
    const checksum=btoa(String.fromCharCode(...new Uint8Array(await crypto.subtle.digest('SHA-256',buffer))));
    requireValid(h['Content-Type']===mime && h['Content-Length']===String(buffer.byteLength) &&
      h['If-None-Match']==='*' && h['x-amz-checksum-sha256']===checksum && h['x-amz-server-side-encryption']==='AES256');
    progress(1,'Đang chuyển ảnh vào S3 mô phỏng trên máy…');
    // Browser sets Content-Length. Never forward arbitrary headers from the response.
    await request(u.url,'PUT',buffer,{'Content-Type':mime,'If-None-Match':'*',
      'x-amz-checksum-sha256':checksum,'x-amz-server-side-encryption':'AES256'});
    sessionStorage.setItem(pendingKey,JSON.stringify({id,inputHash}));
    const ready=await json(jobs+'/'+id+'/complete-upload','POST');
    requireValid(ready.job_id===id && ready.status==='UPLOADED' && ready.input_version_id);
    return poll(id,inputHash,ready.input_version_id);
  }
  async function poll(id,inputHash,version){
    requireValid(idOK(id) && /^[a-f0-9]{64}$/.test(inputHash));
    const deadline=Date.now()+120000;
    while(Date.now()<deadline){
      progress(2,'Đang phân tích bằng CPU trên máy · '+id.slice(0,8));
      await new Promise(resolve=>setTimeout(resolve,450));
      const row=await json(jobs+'/'+id);
      requireValid(row.job_id===id && row.sha256===inputHash);
      if(['FAILED','UPLOAD_PENDING'].includes(row.status))sessionStorage.removeItem(pendingKey);
      requireValid(row.status!=='UPLOAD_PENDING','Ảnh chưa được xác nhận. Kiểm tra lại trước khi chọn ảnh mới.');
      requireValid(row.input_version_id && (!version || row.input_version_id===version));
      if(row.status==='SUCCEEDED'){
        const answer=await results(id,inputHash);
        sessionStorage.removeItem(pendingKey);
        return answer;
      }
      requireValid(['UPLOADED','QUEUED','RUNNING','RETRY_PENDING'].includes(row.status),
        'Phân tích thất bại. Kiểm tra ảnh vuông và mô hình cục bộ.');
    }
    throw new Error('Quá thời gian chờ. Không tự gửi lại ảnh.');
  }
  async function eventData(id,event){
    requireValid(event.job_id===id && event.correction_available===(event.decision==='CORRECT'));
    let correction=null;
    if(event.correction_available){
      const ref=await json(jobs+'/'+id+'/review/correction');
      correction={sha256:ref.sha256,png:await object(ref)};
    }
    return {event,correction};
  }
  async function open(id){
    requireValid(idOK(id));
    const row=await json(jobs+'/'+id);
    requireValid(row.job_id===id && row.status==='SUCCEEDED');
    const checked=await results(id,row.sha256);
    const history=await json(jobs+'/'+id+'/review/history');
    requireValid(Array.isArray(history.items) && history.items.length<=1);
    return {checked,review:history.items.length?await eventData(id,history.items[0]):null};
  }
  async function submit(id,p,mask){
    requireValid(idOK(id));
    const body={request_id:p.request_id,expected_revision:p.expected_revision,decision:p.decision,comment:p.comment};
    if(mask)body.mask_base64=mask;
    const event=await json(jobs+'/'+id+'/review','POST',body);
    requireValid(event.request_id===p.request_id && event.decision===p.decision);
    return eventData(id,event);
  }
  async function history(){
    const data=await json('/mock/web/reviews');
    requireValid(data.scope==='owner_registered_only' && data.next_cursor===null && data.items.every(x=>idOK(x.job_id)));
    return data;
  }
  function pending(){
    try{return JSON.parse(sessionStorage.getItem(pendingKey))}
    catch{sessionStorage.removeItem(pendingKey);return null}
  }
  return {session,controls,analyze,open,submit,history,pending,poll,logged:()=>!!token};
})();
