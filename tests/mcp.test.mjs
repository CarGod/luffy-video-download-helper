import test from 'node:test';
import assert from 'node:assert/strict';
import {createMcpHandler} from '../src/mcp.js';
function fixture(videos=[{id:'one',type:'file',url:'https://example.com/v.mp4'}]) {
 const tab={id:7,url:'https://example.com/watch',title:'Test'}; const calls=[];
 const chrome={tabs:{get:async()=>tab,query:async()=>[tab]}};
 const rpc=async m=>{calls.push(m);if(m.type==='state')return {media:videos,jobs:[{id:'job',status:'complete',headers:{secret:'secret'},path:'/tmp/a.mp4'}]};return 'job';};
 return {handler:createMcpHandler({chrome,rpc}),tab,calls};
}
test('lists active page and routes selected direct download',async()=>{
 const {handler,calls}=fixture();const page=await handler({action:'list'});
 assert.equal(page.tabId,7);assert.equal(calls[0].type,'scan');
 assert.equal((await handler({action:'download',tabId:7,pageUrl:page.page_url})).jobId,'job');
 assert.equal(calls.at(-1).type,'start');
});
test('rejects stale page, ambiguity, foreign IDs and private pages without download',async()=>{
 const {handler,tab,calls}=fixture([{id:'a'},{id:'b'}]);
 for(const data of [{pageUrl:'https://wrong'},{pageUrl:tab.url},{pageUrl:tab.url,mediaId:'foreign'}])
  await assert.rejects(handler({action:'download',tabId:7,...data}));
 tab.incognito=true;await assert.rejects(handler({action:'list'}));
 assert.equal(calls.some(m=>['start','nativeStart'].includes(m.type)),false);
});
test('native page uses no cookies by default and jobs omit internal fields',async()=>{
 const {handler,tab,calls}=fixture([]);tab.url='https://www.youtube.com/watch?v=abc';
 await handler({action:'download',tabId:7,pageUrl:tab.url});
 assert.equal(calls.at(-1).type,'nativeStart');assert.equal(calls.at(-1).cookies,'none');
 assert.equal(calls.at(-1).tabId,7);
 const {jobs}=await handler({action:'jobs'});assert.equal(jobs[0].headers,undefined);
 await assert.rejects(handler({action:'cancel',jobId:'absent'}));
 await assert.rejects(handler({action:'headerRule'}));
});
test('X page downloads carry tab context and preserve requested native options',async()=>{
 const {handler,tab,calls}=fixture([]);tab.url='https://x.com/author/status/123';
 await handler({action:'download',tabId:7,pageUrl:tab.url,quality:'720',format:'mkv',cookies:'none'});
 assert.deepEqual(calls.at(-1),{type:'nativeStart',tabId:7,url:tab.url,title:'Test',quality:'720',format:'mkv',cookies:'none'});
});
test('non-video modes use native on files, HLS and page items with explicit cookies only',async()=>{
 for(const type of ['file','hls','page','dash']){
  const {handler,tab,calls}=fixture(type==='page'?[]:[{id:'one',type,url:'https://example.com/media'}]);
  if(type==='page')tab.url='https://www.youtube.com/watch?v=abc';
  for(const mode of ['audio','subtitles','audio_subtitles']){
   const cookies=mode==='subtitles'?'chrome':'none';
   const result=await handler({action:'download',tabId:7,pageUrl:tab.url,mode,...(cookies==='none'?{}:{cookies})});
   assert.equal(result.transport,'native');
   const call=calls.at(-1);
   assert.equal(call.type,'nativeStart');
   assert.equal(call.mode,mode);
   assert.equal(call.tabId,tab.id);
   assert.equal(call.url,type==='page'?tab.url:'https://example.com/media');
   assert.equal(call.cookies,cookies);
  }
 }
});
test('explicit video retains browser HLS track selection; invalid modes cannot start jobs',async()=>{
 const {handler,tab,calls}=fixture([{id:'one',type:'hls',url:'https://example.com/one.m3u8'}]);
 const request={action:'download',tabId:7,pageUrl:tab.url};
 for(const mode of [null,0,'','all','__proto__','toString',['audio']])
  await assert.rejects(handler({...request,mode}));
 assert.ok(calls.every(c=>!['start','nativeStart'].includes(c.type)));
 await handler({...request,mode:'video',variantIndex:1,audioIndex:0});
 assert.deepEqual(calls.at(-1),{type:'start',mediaId:'one',variantIndex:1,audioIndex:0});
});
test('MCP advertises modes and returns all outputs and detail without private fields',async()=>{
 const paths=['/tmp/a.m4a','/tmp/a.zh.srt'];
 const job={id:'one',mode:'audio_subtitles',status:'complete',path:paths[0],paths,detail:'字幕已保存',cookies:'chrome',headers:{secret:1}};
 const handler=createMcpHandler({chrome:{tabs:{query:async()=>[]}},rpc:async()=>({jobs:[job]})});
 assert.deepEqual((await handler({action:'connection'})).modes,['video','audio','subtitles','audio_subtitles']);
 const {jobs:[saved]}=await handler({action:'jobs',jobId:job.id});
 assert.deepEqual(saved.paths,paths);
 assert.equal(saved.path,paths[0]);
 assert.equal(saved.mode,job.mode);
 assert.equal(saved.detail,job.detail);
 assert.ok(!('cookies' in saved||'headers' in saved));
});
test('Bilibili captions use the selected part page and refuse a stale part',async()=>{
 const {handler,tab,calls}=fixture([{id:'track',type:'file',url:'https://example.com/track.m4s'}]);
 tab.url='https://www.bilibili.com/video/BV1ZZmdzoEho/?p=2';
 const page=await handler({action:'list'});
 assert.equal(page.videos.length,1);
 const request={action:'download',tabId:tab.id,pageUrl:page.page_url,mode:'subtitles'};
 await handler(request);
 assert.equal(calls.at(-1).url,tab.url);
 assert.equal(calls.at(-1).mode,'subtitles');
 tab.url=tab.url.replace('p=2','p=3');
 await assert.rejects(handler(request),/页面已切换/);
 assert.equal(calls.filter(c=>c.type==='nativeStart').length,1);
});
