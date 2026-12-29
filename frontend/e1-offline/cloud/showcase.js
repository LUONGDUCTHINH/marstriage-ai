const el=id=>document.getElementById(id);
const requireValid=valid;
const tabs=el('tabs');
for(const [label,src,detail] of settings.layers){
 const b=document.createElement('button');
 b.textContent=label;
 b.onclick=()=>{
  for(const peer of tabs.children)peer.setAttribute('aria-pressed',String(peer===b));
  el('result').src=src;
  el('caption').textContent=label;
  el('info').textContent=detail;
 };
 tabs.append(b);
}
tabs.firstChild.click();
(async()=>{
 const login=el('login'),logout=el('logout'),dry=el('dry');
 const status=msg=>{el('auth').textContent=msg};
 if(!settings.keys.length){login.disabled=true;return}
 const auth=cognitoSession(settings);
 login.onclick=async()=>{
  login.disabled=true;
  try{await auth.login()}catch{status('Không thể đăng nhập');login.disabled=false}
 };
 logout.onclick=()=>auth.logout();
 if(location.pathname!=='/auth/callback')return;
 try{
  await auth.finish();
  await checkAccess(auth.token());
  login.hidden=true;logout.hidden=false;
  status('✓ JWT Cognito hợp lệ');
  el('probe').textContent='Đã kiểm tra chữ ký, ứng dụng, thời hạn và quyền. Có thể thử phản hồi HOLD mô phỏng.';
  // Local stub only. No token or authorization header leaves this browser.
  const run=prepareProbe(settings,async(url,opts)=>{
   requireValid(opts.method==='GET'&&url===settings.apiOrigin+'/web/jobs/'+settings.approvedJob);
   return Response.json({message:'HOLD'},{status:503});
  });
  dry.disabled=false;
  dry.onclick=async()=>{
   dry.disabled=true;
   try{await run(auth.token());el('probe').textContent='✓ Mô phỏng 503 HOLD thành công. Không gửi JWT đến API.'}
   catch{el('probe').textContent='Không thể kiểm tra. Hãy đăng nhập lại.'}
  };
  const expire=setInterval(()=>{if(!auth.token()){clearInterval(expire);dry.disabled=true;login.hidden=false;status('Phiên đã hết hạn')}},5000);
 }catch{status('Cần đăng nhập lại');dry.disabled=true}
})();
