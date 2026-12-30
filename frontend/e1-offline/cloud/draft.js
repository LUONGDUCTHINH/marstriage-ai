// One temporary encrypted draft per login. The tab key travels only with PKCE
// session state, never in a URL, token exchange or IndexedDB.
async function draftStore(id, value) {
  const db = await new Promise((resolve,reject)=>{
    const req=indexedDB.open('e1-drafts',1);
    req.onupgradeneeded=()=>req.result.createObjectStore('images');
    req.onsuccess=()=>resolve(req.result);
    req.onerror=()=>reject(req.error);
  });
  try {
    return await new Promise((resolve,reject)=>{
      const tx=db.transaction('images','readwrite'), store=tx.objectStore('images');
      const read=store.get(id);
      store.delete(id);
      const cursor=store.openCursor();
      cursor.onsuccess=()=>{
        const row=cursor.result;
        if (!row) return;
        if (row.value.until<=Date.now()) row.delete();
        row.continue();
      };
      if(value) store.put(value,id);
      tx.oncomplete=()=>resolve(read.result);
      tx.onabort=()=>reject(tx.error);
    });
  } finally { db.close(); }
}

async function draftCipher(raw, state, cfg, type, iv) {
  const key=await crypto.subtle.importKey('raw',new Uint8Array(raw),'AES-GCM',false,['encrypt','decrypt']);
  const context=JSON.stringify([state,cfg.approvedJob,cfg.claimToken,type]);
  return [ {name:'AES-GCM',iv,additionalData:new TextEncoder().encode(context)}, key ];
}

async function saveDraft(file,state,cfg) {
  const raw=Array.from(crypto.getRandomValues(new Uint8Array(32)));
  const iv=crypto.getRandomValues(new Uint8Array(12)), type=file.type;
  const args=await draftCipher(raw,state,cfg,type,iv);
  const body=await crypto.subtle.encrypt(...args,await file.arrayBuffer());
  await draftStore(state,{iv,type,body,until:Date.now()+300000});
  return raw;
}

async function restoreDraft({state,draft},cfg) {
  const row=await draftStore(state);
  requireValid(row && row.until>Date.now());
  const args=await draftCipher(draft,state,cfg,row.type,row.iv);
  const bytes=await crypto.subtle.decrypt(...args,row.body);
  return new File([bytes],row.type==='image/png'?'preview.png':'preview.jpg',{type:row.type});
}
