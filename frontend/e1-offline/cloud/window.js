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
  $('login').textContent = mock ? 'Đăng nhập mô phỏng' : 'Đăng nhập AWS Cognito';
  $('login').onclick = async () => {
    $('login').disabled = true;
    notice('Đang chuyển tới Cognito…');
    try { requireValid(canStart()); await auth.login(); }
    catch { notice('Không thể đăng nhập hoặc đã hết thời gian gửi ảnh.'); $('login').disabled = !canStart(); }
  };
  if (location.pathname === '/auth/callback') {
    $('login').disabled = true;
    try { await auth.finish(); }
    catch { $('login').disabled = false; notice('Phiên đăng nhập không hợp lệ hoặc đã hết hạn.'); return; }
  }
  if (!auth.token()) { notice('Đăng nhập để phân tích một ảnh PNG hoặc JPEG.'); return; }
  $('login').hidden = true;
  $('logout').hidden = $('selectImage').hidden = false;
  $('logout').onclick = () => { previewImage($('preview'),null); active = null; $('workspace').hidden = true; auth.logout(); };
  notice('PNG hoặc JPEG đến 4096 px, 10 MiB. Ảnh chữ nhật sẽ được cắt vuông ở giữa. Chỉ gửi một lần.');
  const pause = ms => new Promise(resolve => setTimeout(resolve, ms));
  let sent = false, last = -Infinity, checking = false;
  const send = async (url, options) => {
    if (new URL(url).origin === config.apiOrigin) {
      // Pace sequential API calls below the stage limit. Never replay an ambiguous request.
      const wait = last + 1150 - performance.now();
      if (!mock && wait > 0) await pause(wait);
      last = performance.now();
      if (options.method === 'POST') requireValid(canStart());
    }
    return fetch(url, options);
  };
  const analyze = awsJob({...config, token:auth.token, send, pause, progress: text =>
    notice(text === 'Theo dõi trạng thái' ? 'Đã tải lên S3. Đang chờ xác nhận và xử lý trên Fargate…' : text)});
  $('selectImage').onclick = () => $('image').click();
  let prepared;
  $('image').onchange = () => {
    if (sent || checking) return;
    const file = $('image').files[0];
    previewImage($('preview'),null);
    $('submitJob').disabled = !file;
    $('fileName').textContent = '';
    prepared = file && prepareImage(file).then(result => {
      if ($('image').files[0] === file) {
        previewImage($('preview'),result.file);
        $('fileName').textContent = result.caption;
      }
      return result.file;
    }).catch(()=>{ if ($('image').files[0] === file) notice('Ảnh không hợp lệ.'); return null; });
  };
  $('submitJob').onclick = async () => {
    if (sent || checking) return;
    checking = true;
    $('submitJob').disabled = $('selectImage').disabled = $('logout').disabled = true;
    try {
      const file = await prepared;
      requireValid(file);
      const data = await file.arrayBuffer();
      if (!canStart()) { notice('Đã hết thời gian gửi ảnh. Không gửi lại.'); return; }
      if (!auth.token(855000)) { notice('Phiên còn quá ngắn. Đăng xuất và đăng nhập lại.'); return; }
      const claim = 'e1.sent.' + config.approvedJob;
      if (config.claimToken) {
        const response = await fetch('/claim',{method:'POST',body:data,redirect:'error',credentials:'omit',
          headers:{'X-E1-Session':config.claimToken,'Content-Type':'application/octet-stream'},
          signal:AbortSignal.timeout(10000)});
        requireValid(response.status===204);
      } else if (!mock) {
        if (localStorage.getItem(claim)) { sent = true; notice('Đã gửi yêu cầu cho phiên này. Không gửi lại.'); return; }
        localStorage.setItem(claim,'1');
      }
      sent = true;
      $('jobId').textContent = 'Job ' + config.approvedJob;
      active = await analyze(data, file.type, config.approvedJob);
      summary(); reset(); $('workspace').hidden = false;
      notice('Đã xác minh 13/13 tệp · Chỉ xem');
    } catch {
      active = null; $('workspace').hidden = true;
      notice(sent ? 'Đã dừng theo dõi. Job có thể vẫn chạy. Không gửi lại.' : 'Ảnh không hợp lệ. Chọn PNG hoặc JPEG.');
    } finally {
      checking = false;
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
