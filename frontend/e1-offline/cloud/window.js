// Rendered only by the separate demo window builder. No runtime flag in URL or storage.
async function runWindow(config) {
  const mock = config.runtime === 'REHEARSAL';
  requireValid(location.origin === 'http://localhost:5173' && config.frontendOrigin === location.origin);
  requireValid(/^[a-f0-9]{32}$/.test(config.approvedJob));
  requireValid(mock
    ? config.apiOrigin === 'https://api.invalid' && config.bucketOrigin === 'https://objects.invalid' &&
      config.issuerOrigin === 'https://login.invalid' && config.clientId === 'offline'
    : config.runtime === 'ONE_JOB' && /^https:\/\/[a-z0-9]+\.execute-api\.ap-southeast-2\.amazonaws\.com$/.test(config.apiOrigin) &&
      /^https:\/\/marstriage-ai-e1-dev-artifacts-\d{12}\.s3\.ap-southeast-2\.amazonaws\.com$/.test(config.bucketOrigin) &&
      /^https:\/\/marstriage-dev-\d{12}\.auth\.ap-southeast-2\.amazoncognito\.com$/.test(config.issuerOrigin));
  const canStart = () => mock || (Number.isSafeInteger(config.startBefore) &&
    Date.now() < config.startBefore && config.startBefore <= Date.now() + 300000);
  const notice = text => { $('notice').textContent = text; };
  const auth = cognitoSession(config);
  document.querySelector('.scenario').remove();
  document.querySelector('.intro small').textContent = mock ? 'AWS · MÔ PHỎNG' : 'AWS · SYDNEY · FARGATE';
  document.querySelector('.system').textContent = mock ? 'Mô phỏng ngoại tuyến' : 'AWS Cloud · 1 ảnh';
  document.querySelector('footer').textContent = 'Kết quả nghiên cứu. Không dùng để xác nhận an toàn di chuyển.';
  const controlled=config.controllerReceipt===true;
  const prompt=controlled?'Ảnh chỉ ở trên máy. Đăng nhập rồi bấm Phân tích AI.':'Ảnh chỉ ở trên máy. Đăng nhập rồi bấm Phân tích AI trong 15 giây.';
  $('login').textContent = mock ? 'Đăng nhập mô phỏng' : 'Đăng nhập AWS Cognito';
  let prepared=null, sent=false, checking=false, last=-Infinity, signedIn=false;
  const select = async file => {
    prepared=null;
    previewImage($('preview'),null);
    $('submitJob').disabled=true;
    $('fileName').textContent='';
    if (!file) return;
    $('login').disabled=$('selectImage').disabled=true;
    try {
      const result=await prepareImage(file);
      prepared=result.file;
      previewImage($('preview'),prepared);
      $('fileName').textContent=result.caption;
      $('submitJob').disabled=!signedIn;
      notice(signedIn ? 'Ảnh đã sẵn sàng. Bấm Phân tích AI ngay để gửi một lần.' :
        prompt);
    } catch { notice('Ảnh không hợp lệ. Chọn PNG hoặc JPEG.'); }
    finally { $('selectImage').disabled=false; $('login').disabled=!canStart(); }
  };
  $('selectImage').onclick=()=>$('image').click();
  $('image').onchange=()=>{
    if (!sent && !checking && !$('selectImage').disabled) select($('image').files[0]);
  };
  let redirecting=false;
  window.addEventListener('pageshow',event=>{
    // A cancelled sign-in can restore the frozen page from the browser cache.
    if(!event.persisted || !redirecting || signedIn || sent) return;
    redirecting=false;
    $('login').disabled=!canStart();
    $('selectImage').disabled=false;
    notice(canStart()?'Đăng nhập bị gián đoạn. Bạn có thể đăng nhập lại.':'Phiên gửi ảnh đã đóng.');
  });
  $('login').onclick = async () => {
    if(redirecting || signedIn || sent) return;
    redirecting=true;
    $('login').disabled=$('selectImage').disabled=true;
    notice('Đang chuyển tới Cognito…');
    try {
      requireValid(canStart());
      await auth.login(prepared ? state=>saveDraft(prepared,state,config) : undefined);
    } catch {
      redirecting=false;
      notice('Không thể giữ ảnh hoặc đăng nhập. Kiểm tra dung lượng và thời hạn phiên.');
      $('selectImage').disabled=false;
      $('login').disabled=!canStart();
    }
  };
  let saved;
  if (location.pathname === '/auth/callback') {
    $('login').disabled=true;
    notice('Đang xác minh phiên Cognito…');
    try { saved=await auth.finish(); requireValid(auth.token()); }
    catch { $('login').disabled=false; notice('Phiên đăng nhập không hợp lệ hoặc đã hết hạn.'); return; }
  }
  $('selectImage').hidden=false;
  if (!saved) {
    notice('Chọn ảnh trước khi đăng nhập. PNG hoặc JPEG đến 10 MiB, 4096 px mỗi chiều. Ảnh sẽ được cắt vuông ở giữa.');
    return;
  }
  signedIn=true;
  $('login').hidden=true;
  $('logout').hidden=false;
  $('logout').onclick = () => { previewImage($('preview'),null); active = null; $('workspace').hidden = true; auth.logout(); };
  notice('Chọn một ảnh để phân tích. Chỉ gửi một lần.');
  if (saved.draft) {
    $('selectImage').disabled=true;
    try { await select(await restoreDraft(saved,config)); }
    catch { $('selectImage').disabled=false; notice('Không khôi phục được ảnh. Chọn lại ảnh.'); }
  }
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  let stage='Kiểm tra ảnh';
  const navigation=document.querySelector('.switch');
  const blockNavigation=locked=>{
    if(navigation) navigation.inert=locked;
    const back=$('localInput').querySelector('a');
    if(back)back.inert=locked;
  };

  const send = async (url, options) => {
    if (new URL(url).origin === config.apiOrigin) {
      // Pace sequential API calls below the stage limit. Never replay an ambiguous request.
      const wait = last + 1150 - performance.now();
      if (!mock && wait > 0) await pause(wait);
      last = performance.now();
      if (options.method === 'POST') requireValid(canStart());
      if (url.endsWith('/complete-upload')) stage='Xác nhận phiên bản ảnh trên S3';
    }
    if(options.method==='PUT')requireValid(canStart());
    return fetch(url, options);
  };
  let ticket;
  async function receipt(version,progress){
    const local=(path,body)=>fetch(path,{method:'POST',body,credentials:'omit',redirect:'error',cache:'no-store',
      headers:{'X-E1-Session':config.claimToken,'X-E1-Receipt':ticket,'Content-Type':'text/plain'},
      signal:AbortSignal.timeout(10000)});
    requireValid((await local('/confirm',version)).status===202);
    const until=performance.now()+875000;
    while(performance.now()<until){
      const response=await local('/outcome','');
      requireValid(response.ok);
      const pack=await response.json();
      if(pack.status==='SUCCEEDED'){progress('Kiểm tra 13 tệp kết quả');return pack}
      requireValid(['VERIFYING','UPLOADED'].includes(pack.status));
      progress(pack.status==='UPLOADED'?'Theo dõi trạng thái':'Xác nhận ảnh trên S3');
      await pause(mock?50:2000);
    }
    throw Error('timeout');
  }
  const analyze = awsJob({...config,receipt:config.controllerReceipt?receipt:undefined, token:auth.token, send, pause, progress: text => {
      stage=text;
      notice(text === 'Theo dõi trạng thái' ? 'Ảnh đã được xác nhận. Đang chờ kết quả từ Fargate…' : text);
    }});
  $('submitJob').onclick = async () => {
    if (sent || checking) return;
    checking = true;
    blockNavigation(true);
    $('submitJob').disabled = $('selectImage').disabled = $('logout').disabled = true;
    try {
      const file = await prepared;
      requireValid(file);
      const data = await file.arrayBuffer();
      if (!canStart() || (!mock && config.startBefore-Date.now()<45000)) { notice('Cửa sổ gửi ảnh còn dưới 45 giây. Đã khóa yêu cầu mới.'); return; }
      if (!auth.token(controlled?60000:855000)) { notice('Phiên còn quá ngắn. Đăng xuất và đăng nhập lại.'); return; }
      const claim = 'e1.sent.' + config.approvedJob;
      if (config.claimToken) {
        stage='Xác nhận một lượt gửi';
        sent=true;
        const response = await fetch('/claim',{method:'POST',body:data,redirect:'error',credentials:'omit',
          headers:{'X-E1-Session':config.claimToken,'Content-Type':'application/octet-stream'},
          signal:AbortSignal.timeout(10000)});
        if(config.controllerReceipt){
          requireValid(response.status===200);
          ticket=await response.text();
          requireValid(/^[a-f0-9]{64}$/.test(ticket));
        }else requireValid(response.status===204);
      } else if (!mock) {
        if (localStorage.getItem(claim)) { sent = true; notice('Đã gửi yêu cầu cho phiên này. Không gửi lại.'); return; }
        localStorage.setItem(claim,'1');
      }
      sent = true;
      $('jobId').textContent = 'Job ' + config.approvedJob;
      active = await analyze(data, file.type, config.approvedJob);
      summary(); reset(); $('workspace').hidden = false;
      notice('Đã xác minh 13/13 tệp · Chỉ xem');
      const list=document.createElement('details'), label=document.createElement('summary');
      label.textContent='Xem danh sách 13 tệp kết quả';
      list.append(label);
      for(const name of ['input_resized.png','mask_color.png','mask_ids.png','overlay.png','result.json',
          ...keys.flatMap(k=>[k+'.npy',k+'_preview.png'])]){
        const line=document.createElement('div'),download=document.createElement('button');
        download.textContent='Tải '+name;
        download.onclick=()=>{
          if(!active)return;
          const link=document.createElement('a');
          link.href=URL.createObjectURL(new Blob([active.raw[name]]));
          link.download=name;
          link.click();
          setTimeout(()=>URL.revokeObjectURL(link.href),30000);
        };
        line.append(download);
        list.append(line);
      }
      $('notice').append(list);
      $('preview').hidden=true;
      $('workspace').setAttribute('tabindex','-1');
      $('workspace').focus({preventScroll:true});
      $('notice').scrollIntoView({block:'start'});
    } catch {
      active = null; $('workspace').hidden = true;
      notice(sent ? 'Đã dừng theo dõi. Bước cuối: '+stage+'. Không gửi lại.' : 'Ảnh không hợp lệ. Chọn PNG hoặc JPEG.');
    } finally {
      checking = false;
      blockNavigation(false);
      $('logout').disabled = false;
      $('selectImage').disabled = sent;
      if (sent) { $('image').value = ''; prepared = null; }
    }
  };
}
runWindow(JSON.parse($('data').textContent)).catch(()=>{
  $('localInput').inert = true;
  $('notice').textContent = 'Phiên Cloud đang khóa.';
});
