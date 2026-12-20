import test from 'node:test';
import assert from 'node:assert/strict';
import { pageVideo, videoList } from '../src/list-model.js';
import { classify } from '../src/media.js';
import { resolvePageDownload } from '../src/page-media.js';

const video = 'https://www.bilibili.com/video/BV1ZZmdzoEho/';
test('Bilibili presents one full page even before playback, ignoring partial media and recommendations', () => {
  for (const url of [video, video+'?p=2&t=4', 'https://m.bilibili.com/video/av123', 'https://bilibili.com/video/BV1ZZmdzoEho']) {
    const tab = {url,title:'test'};
    const page = {id:'page:'+url,url,title:'test',type:'page'};
    assert.deepEqual(videoList([],tab),[page]);
    assert.deepEqual(videoList([{url:'https://cdn.example/recommendation.mp4',type:'file'}],tab),[page]);
  }
  for (const mime of ['video/mp4','audio/mp4'])
    assert.equal(classify('https://cdn.example/part.m4s?range=1',mime),null);
});
test('Bilibili ignores unrelated pages, lookalike hosts and private tabs', () => {
  for (const url of ['https://www.bilibili.com/',video+'extra',video.replace('BV1ZZ','BV'),
    video.replace('.com/','.com.example/'),video.replace('www.', 'user@www.'),
    video.replace('https:', 'file:'),video.replace('.com/', '.com:8123/')])
    assert.equal(pageVideo({url}),null);
  assert.equal(pageVideo({url:video,incognito:true}),null);
});
test('Bilibili native start rejects stale parts, tolerates hash stripped by httpURL', async () => {
  const message={url:video+'?p=2',tabId:7};
  const tab={url:message.url+'#here'};
  const deps={getTab:async id=>id===7?tab:null};
  assert.equal(await resolvePageDownload(message,deps),message.url);
  tab.incognito=true;
  await assert.rejects(resolvePageDownload(message,deps),/切换/);
  tab.incognito=false;
  tab.url=video+'?p=3';
  await assert.rejects(resolvePageDownload(message,deps),/切换/);
});

test('background handles blocked page injection and refuses old native hosts before audio download', async () => {
  const event=()=>({addListener(listener){this.fire=listener;}});
  const requests=[];
  let status={};
  const port={onMessage:event(),onDisconnect:event(),postMessage(m){
    requests.push(m);
    queueMicrotask(()=>port.onMessage.fire({requestId:m.requestId,ok:true,value:m.type==='status'?status:true}));
  }};
  const fail=async()=>{throw Error('injection denied');};
  const runtime={id:'test',getManifest:()=>({version:'0.6.0'}),getURL:path=>'chrome-extension://test/'+path,getContexts:async()=>[],
    connectNative:()=>port,onMessage:event(),onConnect:event(),onStartup:event()};
  const store={get:async key=>key==='releaseCache'?{releaseCache:{version:'0.6.0',at:Date.now()}}:{},set:async()=>{}};
  globalThis.chrome={runtime,storage:{local:store,session:store},
    tabs:{get:async()=>({url:video}),sendMessage:fail,onUpdated:event(),onRemoved:event()},
    scripting:{executeScript:fail},alarms:{onAlarm:event(),get:async()=>null,create:async()=>{},clear:async()=>{}},
    webRequest:{onCompleted:event(),onErrorOccurred:event(),onHeadersReceived:event(),onBeforeSendHeaders:event()},
    declarativeNetRequest:{getSessionRules:async()=>[],updateSessionRules:async()=>{}},downloads:{onChanged:event()}};
  await import('../src/background.js');
  const rpc=m=>new Promise(resolve=>runtime.onMessage.fire({target:'background',tabId:7,...m},
    {id:'test',url:runtime.getURL('popup.html')},resolve));
  assert.equal((await rpc({type:'scan'})).ok,true);
  const request={type:'nativeStart',url:video,mode:'audio',format:'mp4',cookies:'none',quality:'best'};
  assert.match((await rpc(request)).error,/新版助手/);
  assert.equal(requests.some(m=>m.type==='start'),false);
  status={modes:['video','audio']};
  const result=await rpc(request);
  assert.equal(result.ok,true);
  assert.equal(requests.at(-1).mode,'audio');
  assert.equal((await rpc({type:'state'})).value.jobs[0].mode,'audio');
});
