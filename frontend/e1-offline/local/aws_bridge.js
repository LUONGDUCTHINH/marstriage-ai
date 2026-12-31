// Dependency injection only. No default transport, endpoint, credentials or automatic retry.
function awsJob({apiOrigin,bucketOrigin,token,send,pause,progress,receipt,now=()=>performance.now()}){
  for(const origin of [apiOrigin,bucketOrigin]){
    const u=new URL(origin);
    requireValid(u.protocol==='https:' && u.origin===origin);
  }
  requireValid(apiOrigin!==bucketOrigin);
  let started=false;
  const request=async(url,method,headers={},body)=>{
    const response=await send(url,{method,headers,body,credentials:'omit',redirect:'error',
      referrerPolicy:'no-referrer',cache:'no-store',signal:AbortSignal.timeout(15000)});
    requireValid(response.ok && !response.redirected,'Yêu cầu bị từ chối. Không tự chạy lại.');
    return response;
  };
  async function api(path,payload){
    const access=await token();
    requireValid(typeof access==='string' && /^[-A-Za-z0-9._]+$/.test(access),'Thiếu phiên truy cập.');
    const headers={Authorization:'Bearer '+access};
    if(payload)headers['Content-Type']='application/json';
    return (await request(apiOrigin+'/web/jobs'+path,payload?'POST':'GET',headers,JSON.stringify(payload))).json();
  }
  function objectURL(url){
    const u=new URL(url);
    requireValid(u.origin===bucketOrigin && !u.username && !u.password && !u.hash &&
      u.searchParams.get('X-Amz-Signature') && url.startsWith(bucketOrigin+'/'));
    return u;
  }
  const version=v=>typeof v==='string' && v.length>0 && v!=='null';
  return async function analyze(buffer,type,id=crypto.randomUUID().replaceAll('-','')){
    requireValid(!started && /^[a-f0-9]{32}$/.test(id));
    requireValid(['image/png','image/jpeg'].includes(type) && buffer.byteLength>0 && buffer.byteLength<=10485760);
    started=true;
    const sha=await hash(buffer), path='/'+id;
    progress('Tạo yêu cầu');
    const job=await api('',{request_id:id,content_type:type,size_bytes:buffer.byteLength,sha256:sha});
    const up=job.upload;
    requireValid(job.job_id===id && job.status==='UPLOAD_PENDING' && up.method==='PUT' && up.expires_in_seconds===600);
    const dest=objectURL(up.url);
    requireValid(dest.pathname==='/inputs/jobs/'+id+'/image.'+(type==='image/png'?'png':'jpg') && !dest.searchParams.has('versionId'));
    const headers={'Content-Type':type,'If-None-Match':'*','x-amz-server-side-encryption':'AES256',
      'x-amz-checksum-sha256':btoa(String.fromCharCode(...new Uint8Array(await crypto.subtle.digest('SHA-256',buffer))))};
    // Content-Length is signed but set by the browser.
    requireValid(Object.keys(up.headers).length===5 && up.headers['Content-Length']===String(buffer.byteLength) &&
      Object.entries(headers).every(([k,v])=>up.headers[k]===v));
    progress('Tải ảnh lên');
    const put=await request(up.url,'PUT',headers,buffer);
    const uploadedVersion=put.headers.get('x-amz-version-id');
    progress('Xác nhận ảnh trên S3');
    if(receipt){
      requireValid(uploadedVersion===null || version(uploadedVersion));
      const pack=await receipt(uploadedVersion??'',progress);
      requireValid(pack.job_id===id && pack.status==='SUCCEEDED');
      return validate(pack,sha);
    }
    const done=await api(path+'/complete-upload',{});
    // The API pins the version after checking size, MIME and SHA-256 via HeadObject.
    // Some browser CORS responses omit the PUT version header. Reject any mismatch.
    const pinned=done.input_version_id;
    requireValid(done.job_id===id && done.status==='UPLOADED' && version(pinned) &&
      (uploadedVersion===null || uploadedVersion===pinned));
    progress('Theo dõi trạng thái');
    // 120 s admission + 720 s execution. UI observation only. The server owns the independent 720 s stop deadline.
    const until=now()+840000;
    for(let n=0;n<169;n++){
      if(n)await pause(5000);
      requireValid(now()<=until,'Hết thời gian theo dõi. Không gửi lại.');
      const row=await api(path);
      requireValid(row.job_id===id && row.sha256===sha && row.input_version_id===pinned);
      if(row.status==='SUCCEEDED')break;
      requireValid(['UPLOADED','QUEUED','RUNNING','RETRY_PENDING'].includes(row.status),'Job không thành công.');
      requireValid(n<168,'Dừng theo dõi. Không tự gửi lại job.');
    }
    const pack=await api(path+'/results');
    requireValid(pack.job_id===id && pack.status==='SUCCEEDED' && pack.url_ttl_seconds===300 &&
      pack.model_version==='segformer-b0-e1-20261201' && Object.keys(pack.files).length===13);
    const names=['input_resized.png','mask_color.png','mask_ids.png','overlay.png','result.json',
      ...keys.flatMap(k=>[k+'.npy',k+'_preview.png'])];
    let execution;
    for(const name of names){
      const ref=pack.files[name];
      requireValid(ref && version(ref.version_id) && Number.isSafeInteger(ref.size_bytes) &&
        ref.size_bytes>0 && ref.size_bytes<=52428800 && /^[a-f0-9]{64}$/.test(ref.sha256));
      const u=objectURL(ref.url), run=u.pathname.split('/')[2];
      execution??=run;
      requireValid(run===execution && new RegExp('^'+id+'-[a-f0-9]{32}$').test(run) &&
        u.pathname==='/predictions/'+run+'/'+name && u.searchParams.getAll('versionId').length===1 &&
        u.searchParams.get('versionId')===ref.version_id);
    }
    pack.assets={};
    for(const name of names){
      progress('Xác minh '+(Object.keys(pack.assets).length+1)+'/13');
      const ref=pack.files[name], res=await request(ref.url,'GET');
      requireValid(res.headers.get('x-amz-version-id')===ref.version_id &&
        res.headers.get('content-type')===ref.content_type && Number(res.headers.get('content-length'))===ref.size_bytes);
      const data=new Uint8Array(await res.arrayBuffer());
      requireValid(data.length===ref.size_bytes && await hash(data)===ref.sha256);
      let binary='';
      for(let i=0;i<data.length;i+=16384)binary+=String.fromCharCode(...data.subarray(i,i+16384));
      pack.assets[name]=btoa(binary);
    }
    return validate(pack,sha);
  };
}
