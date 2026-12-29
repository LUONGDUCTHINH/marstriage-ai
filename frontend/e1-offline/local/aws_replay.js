const fixture=JSON.parse($('data').textContent);
document.querySelector('.scenario').remove();
document.querySelector('.intro small').textContent='AWS CLOUD   /   PHÁT LẠI NGOẠI TUYẾN';
document.querySelector('footer').textContent='Kết quả nghiên cứu trên ảnh tổng hợp. Không dùng để xác nhận an toàn di chuyển.';
$('notice').textContent='Không chạy lại mô hình. Chế độ đánh giá đã tắt.';
function replayTransport(f){
  const base='https://api.invalid/web/jobs', job=base+'/'+f.body.request_id;
  let polls=0, step=0;
  return async(url,opt)=>{
    const {method,headers,body}=opt;
    requireValid(opt.credentials==='omit' && opt.redirect==='error' && opt.cache==='no-store' &&
      opt.referrerPolicy==='no-referrer' && !opt.signal.aborted);
    if(new URL(url).origin==='https://api.invalid'){
      requireValid(headers.Authorization==='Bearer offline' && !headers['X-E1-Session']);
      if(method==='POST' && url===base && step===0){
        const input=JSON.parse(body);
        requireValid(Object.entries(f.body).every(([k,v])=>input[k]===v));
        step++;
        return Response.json(f.created);
      }
      if(method==='POST' && url===job+'/complete-upload' && step===2){
        step++;
        return Response.json(f.done);
      }
      requireValid(method==='GET' && step===3);
      if(url===job)return Response.json(polls++===0?f.pending:f.ready);
      requireValid(url===job+'/results' && polls>=2);
      step++;
      return Response.json(f.result);
    }
    requireValid(!new Headers(headers).has('authorization') && !new Headers(headers).has('x-e1-session'));
    if(method==='PUT'){
      requireValid(step===1 && url===f.created.upload.url && Object.keys(headers).length===4 &&
        !new Headers(headers).has('content-length') && await hash(body)===f.body.sha256);
      step++;
      return new Response(null,{headers:{'x-amz-version-id':'offline-input'}});
    }
    requireValid(method==='GET' && step===4 && Object.keys(headers).length===0);
    const name=new URL(url).pathname.split('/').pop(), ref=f.result.files[name];
    requireValid(url===ref.url);
    const data=bytes(f.assets[name]);
    return new Response(data,{headers:{'content-length':String(data.length),'content-type':ref.content_type,
      'x-amz-version-id':ref.version_id}});
  };
}
function replay(f,send=replayTransport(f),progress=()=>{}){
  const analyze=awsJob({apiOrigin:'https://api.invalid',bucketOrigin:'https://objects.invalid',
    token:()=>'offline',send,pause:async()=>{},progress});
  return analyze(bytes(f.image).buffer,'image/png',f.body.request_id);
}
$('replay').onclick=async()=>{
  $('replay').disabled=true;
  try{
    active=await replay(fixture,undefined,text=>{$('notice').textContent=text});
    summary();reset();
    $('notice').textContent='Đã xác minh 13/13 tệp · Chỉ xem';
    $('workspace').hidden=false;
    $('replay').textContent='Đã xác minh';
  }catch{
    active=null;
    $('workspace').hidden=true;
    $('notice').textContent='Không xác minh được dữ liệu. Đã ẩn kết quả.';
  }
};
