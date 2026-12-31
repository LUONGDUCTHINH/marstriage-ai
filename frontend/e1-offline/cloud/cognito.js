// Configuration is provided by the page builder, never by a redirect or query string.
function cognitoSession({issuerOrigin,clientId,frontendOrigin,controllerReceipt}){
  requireValid(location.origin===frontendOrigin && frontendOrigin==='http://localhost:5173');
  const host=new URL(issuerOrigin);
  requireValid(host.protocol==='https:' && host.origin===issuerOrigin && /^[a-z0-9]+$/.test(clientId));
  const callback=frontendOrigin+'/auth/callback', key='e1.pkce.v1';
  const scope='marstriage-api/jobs.access';
  const encode=data=>btoa(String.fromCharCode(...new Uint8Array(data)))
    .replaceAll('+','-').replaceAll('/','_').replace(/=+$/,'');
  const random=()=>encode(crypto.getRandomValues(new Uint8Array(32)));
  let access='', refresh='', expires=0;
  function clear(){
    sessionStorage.removeItem(key);
    access=refresh='';
    expires=0;
  }
  async function login(stage){
    clear();
    const verifier=random(), state=random();
    const challenge=encode(await crypto.subtle.digest('SHA-256',new TextEncoder().encode(verifier)));
    const draft=typeof stage==="function" ? await stage(state) : undefined;
    sessionStorage.setItem(key,JSON.stringify({draft,verifier,state,callback,issuerOrigin,clientId,time:Date.now()}));
    const query=new URLSearchParams({response_type:'code',client_id:clientId,redirect_uri:callback,
      scope,state,code_challenge_method:'S256',code_challenge:challenge});
    const destination=issuerOrigin+'/oauth2/authorize?'+query;
    // Don't leave the disabled login form in the cloud tab's Back history.
    if(controllerReceipt===true) location.replace(destination);
    else location.assign(destination);
  }
  async function finish(){
    const url=new URL(location.href);
    history.replaceState(null,'',controllerReceipt===true?'/aws':'/');
    const raw=sessionStorage.getItem(key);
    clear();
    const saved=JSON.parse(raw), params=url.searchParams;
    const one=k=>params.getAll(k).length===1 && params.get(k);
    const age=Date.now()-saved?.time;
    requireValid(url.origin+url.pathname===callback && !url.hash && !params.has('error') &&
      saved && saved.clientId===clientId && saved.issuerOrigin===issuerOrigin && saved.callback===callback &&
      age>=0 && age<300000 && /^[A-Za-z0-9_-]{43}$/.test(saved.verifier) &&
      one('state')===saved.state && one('code'));
    const body=new URLSearchParams({grant_type:'authorization_code',client_id:clientId,
      redirect_uri:callback,code:one('code'),code_verifier:saved.verifier});
    const res=await fetch(issuerOrigin+'/oauth2/token',{method:'POST',body,credentials:'omit',
      cache:'no-store',redirect:'error',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(15000)});
    requireValid(res.ok && !res.redirected);
    const data=await res.json();
    requireValid(data.token_type?.toLowerCase()==='bearer' && typeof data.access_token==='string' &&
      /^[a-zA-Z0-9._-]+$/.test(data.access_token) && Number.isInteger(data.expires_in) &&
      data.expires_in>30 && data.expires_in<=86400 &&
      (data.scope===undefined || data.scope.split(' ').includes(scope)));
    // API Gateway and the guarded handler verify the access token and claims.
    refresh=data.refresh_token || '';
    access=data.access_token;
    expires=Date.now()+(data.expires_in-30)*1000;
    return {state:saved.state,draft:saved.draft};
  }
  function token(minimum=0){
    if(Date.now()>=expires)clear();
    return expires-Date.now()>=minimum?access:'';
  }
  async function current(){
    if(expires-Date.now()>45000)return access;
    requireValid(refresh && access);
    const res=await fetch(issuerOrigin+'/oauth2/token',{method:'POST',credentials:'omit',
      redirect:'error',cache:'no-store',referrerPolicy:'no-referrer',signal:AbortSignal.timeout(15000),
      body:new URLSearchParams({grant_type:'refresh_token',refresh_token:refresh,client_id:clientId})});
    requireValid(res.ok && !res.redirected);
    const data=await res.json();
    requireValid(data.token_type?.toLowerCase()==='bearer' && typeof data.access_token==='string' &&
      /^[a-zA-Z0-9._-]+$/.test(data.access_token) && Number.isInteger(data.expires_in) &&
      data.expires_in>75 && data.expires_in<=86400);
    refresh=data.refresh_token || refresh;
    expires=Date.now()+(data.expires_in-30)*1000;
    access=data.access_token;
    return access;
  }
  function logout(){
    clear();
    location.replace(issuerOrigin+'/logout?'+new URLSearchParams({client_id:clientId,logout_uri:frontendOrigin+'/'}));
  }
  return {login,finish,token,logout,current};
}
