import assert from 'node:assert/strict';
import {pathToFileURL} from 'node:url';

const tick = () => new Promise(resolve => setImmediate(resolve));
const nodes = new Map();
const storage = new Map();
let channel;
const navigation = [];
globalThis.window = new EventTarget();
window.location = {replace(path) { navigation.push(path); }, reload() { navigation.push('reload'); }};
globalThis.document = new EventTarget();
document.documentElement = {style: {visibility: 'visible'}};
document.visibilityState = 'visible';
document.body = {removeAttribute() {}, replaceChildren() {}};
document.getElementById = name => {
  if (!nodes.has(name)) nodes.set(name, {hidden: false, addEventListener() {}});
  return nodes.get(name);
};
globalThis.sessionStorage = {getItem: key => storage.get(key) ?? null, setItem: (key, value) => storage.set(key, value), removeItem: key => storage.delete(key)};
window.sessionStorage = globalThis.sessionStorage;
globalThis.BroadcastChannel = class {constructor() { channel = this; }};
const info = {authenticated:true, workspace_id:1, context_id:'00000000-0000-4000-8000-000000000001', kind:'demo', can_manage_sources:false, expires_at:'2099-01-01T00:00:00Z', development:true};
const replacement = {...info, context_id:'00000000-0000-4000-8000-000000000002'};
const session = await import(pathToFileURL(process.argv[2]));

if (process.argv[3] === 'stale-check') {
  let calls = 0, releaseOld, releaseNew;
  globalThis.fetch = async () => {
    calls++;
    if (calls === 1) return Response.json(info);
    if (calls === 2) return new Promise(resolve => {releaseOld = resolve;});
    return new Promise(resolve => {releaseNew = resolve;});
  };
  await session.bootstrapSession();
  const {recoveryStorage} = await import(pathToFileURL(process.argv[2].replace('session.js', 'session-storage.js')));
  recoveryStorage().setItem('onboard-hq:pending-comment:v1', '{"synthetic":"old"}');
  window.dispatchEvent(new Event('focus'));
  await tick();
  channel.onmessage({data:{action:'logout'}});
  releaseOld(Response.json(info));
  await tick();
  assert.equal(document.documentElement.style.visibility, 'hidden', 'An old check restored private data after invalidation');
  assert.equal(calls, 3, 'A notice received during a check must queue a fresh check');
  releaseNew(Response.json(replacement));
  await tick();
  assert.deepEqual(navigation, ['/']);
  assert.equal(storage.get('onboard-hq:pending-comment:v1'), undefined);
} else {
  const protectedInfo = {...info, development:false, expires_at:new Date(Date.now()+60_000).toISOString()};
  let revoked = false;
  let applied = 0;
  globalThis.fetch = async path => {
    if (path === '/auth/session') return revoked ? Response.json({code:'authentication_required'}, {status:401}) : Response.json(protectedInfo);
    if (path === '/qa/ask') {
      const answer = {request_id:'synthetic-request',provider_id:1,question:'Synthetic question',outcome:'cannot_answer',claims:[],state:'completed',completed_at:null};
      const frame = {type:'section',request_id:answer.request_id,provider_id:1,answer};
      revoked = true;
      return new Response(JSON.stringify(frame)+'\n', {headers:{'Content-Type':'application/x-ndjson'}});
    }
    throw Error('Unexpected request');
  };
  const realTimeout = globalThis.setTimeout;
  globalThis.setTimeout = () => 0;
  await session.bootstrapSession();
  globalThis.setTimeout = realTimeout;
  const {askStream} = await import(pathToFileURL(process.argv[2].replace('session.js','ask-stream.js')));
  await assert.rejects(askStream({request_id:'synthetic-request',provider_id:1,question:'Synthetic question'}, {signal:new AbortController().signal,onSection(){applied++;}}));
  assert.equal(applied, 0, 'A revoked frame was applied before the captured session was revalidated');
}
