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
test('YouTube and X watch pages use the selected page for every MCP mode',async()=>{
 for(const url of ['https://www.youtube.com/watch?v=abc123','https://m.youtube.com/shorts/abc123',
  'https://youtu.be/abc123','https://x.com/author/status/123','https://twitter.com/author/status/123/video/2']){
  const {handler,tab,calls}=fixture();
  tab.url=url;
  const page=await handler({action:'list'});
  const item=page.videos.find(v=>v.type==='page');
  assert.equal(item.url,url);
  const request={action:'download',tabId:page.tabId,pageUrl:page.page_url,mediaId:item.id};
  for(const mode of ['video','audio','subtitles','audio_subtitles']){
   const result=await handler({...request,mode});
   assert.equal(result.transport,'native');
   const call=calls.at(-1);
   assert.deepEqual([call.type,call.url,call.tabId,call.mode??'video',call.cookies],
    ['nativeStart',url,tab.id,mode,'none']);
  }
  tab.url='https://example.org/other';
  await assert.rejects(handler({...request,mode:'audio_subtitles'}),/页面已切换/);
  assert.equal(calls.filter(m=>m.type==='nativeStart').length,4);
 }
});
test('X stream selections keep their exact asset and tab context for native extraction',async()=>{
 const media=[
  {id:'master',type:'hls',url:'https://video.twimg.com/amplify_video/456/pl/master.m3u8'},
  {id:'full',type:'file',url:'https://video.twimg.com/ext_tw_video/789/pu/vid/1280x720/full.mp4'},
 ];
 const {handler,tab,calls}=fixture(media);
 tab.url='https://x.com/author/status/123';
 const page=await handler({action:'list'});
 for(const item of media){
  const request={action:'download',tabId:page.tabId,pageUrl:page.page_url,mediaId:item.id};
  assert.equal((await handler(request)).transport,'browser');
  assert.equal(calls.at(-1).mediaId,item.id);
  for(const mode of ['audio','subtitles','audio_subtitles']){
   await handler({...request,mode});
   const call=calls.at(-1);
   assert.deepEqual([call.type,call.tabId,call.mode,call.url,call.cookies],
    ['nativeStart',tab.id,mode,item.url,'none']);
  }
 }
});
test('MCP preserves a missing caption warning and a rate limit error without claiming a subtitle file',async()=>{
 const jobs=[
  {id:'x',status:'complete',mode:'audio_subtitles',detail:'音频已保存。当前没有可用字幕',path:'/out/x.m4a',paths:['/out/x.m4a']},
  {id:'youtube',status:'error',mode:'subtitles',error:'字幕请求被限流，请稍后重试'},
 ];
 const handler=createMcpHandler({chrome:{},rpc:async()=>({jobs})});
 const {jobs:[audio,limited]}=await handler({action:'jobs'});
 assert.deepEqual(audio.paths,[audio.path]);
 assert.equal(audio.detail,jobs[0].detail);
 assert.equal(limited.error,jobs[1].error);
 assert.deepEqual(limited.paths,[]);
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

test('MCP offline paths require no tab and whitelist RPC fields',async()=>{
 const calls=[];
 const handler=createMcpHandler({chrome:{},rpc:async m=>{calls.push(m);return 'job';}});
 const recentId='x:123:ext_tw_video/987';
 await handler({action:'recent',type:'cancel',site:'x',limit:1});
 assert.deepEqual(calls.pop(),{type:'recent',site:'x',limit:1,since:undefined,until:undefined});
 await handler({action:'clearRecent',before:100,all:false,type:'start'});
 assert.deepEqual(calls.pop(),{type:'clearRecent',site:undefined,before:100,all:false});
 const result=await handler({action:'downloadRecent',recentId,mode:'audio',xAsset:'other'});
 assert.equal(result.jobId,'job');
 assert.deepEqual(calls.pop(),{type:'nativeStart',recentId,mode:'audio',quality:'best',format:'mp4',cookies:'none'});
 await handler({action:'subtitleText',recentId});
 assert.deepEqual(calls.pop(),{type:'subtitleText',recentId,cookies:'none'});
 const url='https://x.com/name/status/1';
 await handler({action:'subtitleText',url,cookies:'edge'});
 assert.deepEqual(calls.pop(),{type:'subtitleText',url,cookies:'edge'});
 for(const extra of [{url},{tabId:8},{mediaId:'one'},{variantIndex:0},{recentId:''}])
   await assert.rejects(handler({action:'downloadRecent',recentId,...extra}));
 await assert.rejects(handler({action:'subtitleText',recentId,url}));
 await assert.rejects(handler({action:'downloadRecent'}));
 assert.equal(calls.length,0);
});

test('tab subtitle text retains checks on page identity and media selection',async()=>{
 const {handler,tab,calls}=fixture([{id:'one',url:'https://video.twimg.com/ext_tw_video/77/pl/v.m3u8',type:'hls'}]);
 tab.url='https://x.com/u/status/1';
 const m={action:'subtitleText',tabId:7,pageUrl:tab.url};
 await assert.rejects(handler(m),/media_id/);
 await handler({...m,mediaId:'one'});
 assert.deepEqual(calls.at(-1),{type:'subtitleText',tabId:7,url:'https://video.twimg.com/ext_tw_video/77/pl/v.m3u8',cookies:'none'});
 tab.url='https://x.com/home';
 await assert.rejects(handler({...m,mediaId:'one'}),/页面已切换/);
});
