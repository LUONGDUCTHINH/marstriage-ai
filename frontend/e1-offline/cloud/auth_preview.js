function requireValid(ok){if(!ok)throw new Error('Invalid session')}
(async()=>{
  const login=document.getElementById('login'), logout=document.getElementById('logout');
  const status=document.getElementById('status');
  const auth=cognitoSession(settings);
  login.onclick=async()=>{
    login.disabled=true;
    try{await auth.login()}catch{status.textContent='Không thể đăng nhập.';login.disabled=false}
  };
  logout.onclick=()=>auth.logout();
  if(location.pathname==='/auth/callback'){
    try{
      await auth.finish();
      requireValid(auth.token());
      login.hidden=true;
      logout.hidden=false;
      status.textContent='Đã nhận token từ Cognito. Chưa kiểm tra quyền API. Runtime vẫn khóa.';
      return;
    }catch{
      status.textContent='Phiên không hợp lệ hoặc đã hết hạn. Hãy đăng nhập lại.';
    }
  }
  login.disabled=false;
})().catch(()=>{document.getElementById('login').disabled=true});
