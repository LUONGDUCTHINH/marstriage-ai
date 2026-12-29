// Standalone rehearsal. No transport, credentials or automatic UI binding.
const valid = condition => { if (!condition) throw Error('Probe rejected'); };
const bytes = value => Uint8Array.from(atob(value.replaceAll('-', '+').replaceAll('_', '/')), c => c.charCodeAt(0));
const parse = value => JSON.parse(new TextDecoder().decode(bytes(value)));

function prepareProbe({issuer, clientId, keys, apiOrigin, approvedJob}, send) {
  valid(/^https:\/\/[a-z0-9]+\.execute-api\.ap-southeast-2\.amazonaws\.com$/.test(apiOrigin));
  valid(/^https:\/\/cognito-idp\.ap-southeast-2\.amazonaws\.com\/ap-southeast-2_[a-zA-Z0-9]+$/.test(issuer));
  valid(/^[a-f0-9]{32}$/.test(approvedJob) && typeof clientId === 'string' && clientId.length > 0);
  let used = false;
  return async token => {
    valid(!used);
    used = true;
    const parts = token.split('.');
    valid(parts.length === 3 && parts.every(v => /^[A-Za-z0-9_-]+$/.test(v)));
    const header = parse(parts[0]);
    valid(header.alg === 'RS256' && typeof header.kid === 'string');
    const matches = keys.filter(k => k.kid === header.kid && k.use === 'sig' && k.kty === 'RSA' && k.alg === 'RS256');
    valid(matches.length === 1);
    const algorithm = 'RSASSA-PKCS1-v1_5';
    const key = await crypto.subtle.importKey('jwk', matches[0], {name:algorithm, hash:'SHA-256'}, false, ['verify']);
    valid(await crypto.subtle.verify(algorithm, key, bytes(parts[2]), new TextEncoder().encode(parts.slice(0,2).join('.'))));
    const p = parse(parts[1]), now = Date.now()/1000;
    valid(p.iss === issuer && p.token_use === 'access' && p.client_id === clientId);
    valid(p.aud === undefined || p.aud === clientId || (Array.isArray(p.aud) && p.aud.includes(clientId)));
    valid(Number.isFinite(p.exp) && p.exp > now + 10 && Number.isFinite(p.iat) && p.iat <= now);
    valid(p.nbf === undefined || (Number.isFinite(p.nbf) && p.nbf <= now));
    valid(typeof p.scope === 'string' && p.scope.split(' ').includes('marstriage-api/jobs.access'));
    const r = await send(apiOrigin + '/web/jobs/' + approvedJob, {
      method:'GET', headers:{Authorization:'Bearer ' + token}, credentials:'omit',
      redirect:'error', cache:'no-store', referrerPolicy:'no-referrer', signal:AbortSignal.timeout(8000)
    });
    valid(r.status === 503 && !r.redirected && /^application\/json(?:;|$)/i.test(r.headers.get('content-type')));
    const body = await r.json();
    valid(body?.message === 'HOLD' && Object.keys(body).length === 1);
    return 'HOLD';
  };
}
module.exports = prepareProbe;
