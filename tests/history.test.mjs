import test from 'node:test';
import assert from 'node:assert/strict';
import {createHistory, subtitlePage} from '../src/history.js';

const url='https://x.com/test/status/123/video/2';
const sender={tab:{id:1},frameId:0,url};
const report={type:'recordRecent',play:{url:url+'?secret=yes',title:'Test',asset:'ext_tw_video/456',
  sessionId:'demo',watched_seconds:17,duration:78,headers:{authorization:'secret'}}};

test('settings inherit MCP until explicitly changed, rejecting other sites, frames and incognito',async()=>{
 const data={};
 const history=createHistory({get:async()=>({...data}),set:async patch=>Object.assign(data,patch)});
 await history(report,sender);
 assert.deepEqual(await history({type:'historyStatus'}),{enabled:false,count:0});
 data.mcpEnabled=true;
 for(const extra of [{frameId:1},{tab:{incognito:true}},{url:'https://example.org'}])
   await history(report,{...sender,...extra});
 assert.equal(data.recentVideos,undefined);
 await history(report,sender);
 assert.equal(JSON.stringify(data).includes('secret'),false);
 const recentId='x:123:ext_tw_video/456';
 assert.deepEqual(await history({type:'lookup',recentId}),{url,title:'Test',xAsset:'ext_tw_video/456'});
 await history({type:'historySetEnabled',enabled:false});
 assert.deepEqual(await history({type:'historyStatus'}),{enabled:false,count:1});
 assert.deepEqual(await history({type:'clearRecent',all:true}),{cleared:1,count:0});
 await assert.rejects(history({type:'lookup',recentId}),/已失效/);
 await history({type:'historySetEnabled',enabled:true});
 data.mcpEnabled=false;
 await history(report,sender);
 assert.equal(data.recentVideos.length,0);
 await history({...report,resetId:data.historyReset},sender);
 assert.equal(data.recentVideos.length,1);
});

test('concurrent writes and a failed filter do not lose history',async()=>{
 const data={mcpEnabled:true};
 const history=createHistory({get:async()=>({...data}),set:async patch=>Object.assign(data,patch)});
 await Promise.all(['123','456'].map(id=>history({...report,play:{...report.play,url:url.replace('123',id)}},sender)));
 await assert.rejects(history({type:'clearRecent'}));
 const {videos}=await history({type:'recent',site:'x'});
 assert.equal(videos.length,2);
 assert.ok(videos.every(v=>!('_sessions' in v)));
});

test('explicit subtitle URLs resolve to supported pages only',()=>{
 for(const invalid of ['https://evil.invalid/watch?v=X','https://x.com.evil.invalid/u/status/1',
 'https://user:pass@youtube.com/watch?v=1','file:///tmp/a.srt','http://localhost/file',
 'https://video.twimg.com/ext_tw_video/22/pl/file.m3u8','https://x.com/home'])
   assert.throws(()=>subtitlePage(invalid));
 assert.equal(subtitlePage(url+'?ref=abc'),url);
 assert.equal(subtitlePage('https://youtu.be/abc?ref=x'),'https://www.youtube.com/watch?v=abc');
 assert.equal(subtitlePage('https://m.bilibili.com/video/BV1ZZmdzoEho?p=2&t=5'),'https://www.bilibili.com/video/BV1ZZmdzoEho?p=2');
});

test('background re-resolves a recorded clip after the tab closes, then rejects a cleared ID',async()=>{
 const event=()=>({addListener(listener){this.fire=listener;}});
 const data={mcpEnabled:true,releaseCache:{version:'0.6.0',at:Date.now()}};
 const local={get:async()=>({...data}),set:async patch=>Object.assign(data,structuredClone(patch))};
 const calls=[];
 let respond, supportsAsset=false;
 const port={onMessage:event(),onDisconnect:event(),postMessage(m){
   if(m.type==='mcpResponse')return respond(m);
   calls.push(m);
   const value=m.type==='status'?{xAsset:supportsAsset}:m.type==='subtitleText'?{text:'hello',truncated:false}:true;
   queueMicrotask(()=>port.onMessage.fire({requestId:m.requestId,ok:true,value}));
 }};
 const runtime={id:'test',getManifest:()=>({version:'0.6.0'}),getURL:p=>'chrome-extension://test/'+p,
   getContexts:async()=>[],connectNative:()=>port,onMessage:event(),onConnect:event(),onStartup:event()};
 globalThis.chrome={runtime,storage:{local,session:{get:async()=>({}),set:async()=>{}}},
   tabs:{onUpdated:event(),onRemoved:event()},alarms:{onAlarm:event(),get:async()=>({}),create:async()=>{}},
   webRequest:{onCompleted:event(),onErrorOccurred:event(),onHeadersReceived:event(),onBeforeSendHeaders:event()},
   declarativeNetRequest:{getSessionRules:async()=>[],updateSessionRules:async()=>{}},downloads:{onChanged:event()}};
 await import('../src/background.js');
 const rpc=m=>new Promise(resolve=>runtime.onMessage.fire({target:'background',...m},{id:'test',...sender},resolve));
 assert.equal((await rpc(report)).ok,true);
 assert.equal((await rpc({type:'clearRecent',all:true})).ok,false);
 const mcp=request=>new Promise(resolve=>{
   respond=resolve;
   port.onMessage.fire({event:'mcp',requestId:'req',request});
 });
 const {videos}= (await mcp({action:'recent'})).value;
 const recentId=videos[0].recent_id;
 assert.equal((await mcp({action:'downloadRecent',recentId})).ok,false);
 supportsAsset=true;
 assert.equal((await mcp({action:'downloadRecent',recentId})).value.transport,'native');
 assert.deepEqual((await mcp({action:'subtitleText',recentId})).value,{text:'hello',truncated:false});
 const requests=calls.filter(m=>['start','subtitleText'].includes(m.type));
 assert.deepEqual(requests.map(m=>[m.type,m.url,m.xAsset,m.cookies]),[
   ['start',url,'ext_tw_video/456','none'],['subtitleText',url,'ext_tw_video/456','none']]);
 assert.equal((await mcp({action:'subtitleText',url:'file:///bad'})).ok,false);
 assert.equal((await mcp({action:'clearRecent',site:'x'})).value.cleared,1);
 assert.equal((await mcp({action:'downloadRecent',recentId})).ok,false);
 assert.equal(calls.filter(m=>m.type==='start').length,1);
});
