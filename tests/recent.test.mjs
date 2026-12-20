import {test} from 'node:test';
import assert from 'node:assert/strict';
import {runInNewContext} from 'node:vm';
import {buildSync} from 'esbuild';
import {normalizeRecent, validPlaybackSender, watchedEnough, watchDelta, recordRecent, listRecent, clearRecent} from '../src/recent.js';
import {xPlaybackAsset, xPlaybackInfo} from '../src/page-media.js';

const youtube = 'https://www.youtube.com/watch?v=abc-123';
const bili = 'https://www.bilibili.com/video/BV1ab411c7de';
const post = 'https://x.com/user/status/123';
const now = Date.UTC(2026, 11, 20);
const play = {url:youtube, title:'sample', watched_seconds:15, duration:50, sessionId:'a'};

test('only supported playback URLs become canonical identifiers',()=>{
  assert.deepEqual(normalizeRecent({url:youtube+'&list=private&t=90#hash'}), {
    site:'youtube',url:youtube,recent_id:'yt:abc-123',
  });
  assert.equal(normalizeRecent({url:'https://m.youtube.com/shorts/abc-123?share=1'}).recent_id,'yt:abc-123');
  assert.equal(normalizeRecent({url:bili}).recent_id,'bili:BV1ab411c7de:p1');
  assert.deepEqual(normalizeRecent({url:bili+'/?tracking=x&p=2'}), {
    site:'bilibili',url:bili+'?p=2',recent_id:'bili:BV1ab411c7de:p2',
  });
  assert.deepEqual(normalizeRecent({url:post+'/video/2?s=123',asset:'ext_tw_video/999'}), {
    site:'x',url:post+'/video/2',asset:'ext_tw_video/999',recent_id:'x:123:ext_tw_video/999',
  });
  assert.equal(normalizeRecent({url:post}).recent_id,'x:123:video/1');
  for (const url of ['https://youtube.com','https://youtube.com/live/abc','https://youtube.com/watch?v=bad%20id',
    'https://www.bilibili.com/','https://www.bilibili.com/video/av123',bili+'?p=0','https://x.com/home',
    'https://x.com.evil/status/123', 'https://user:pass@x.com/user/status/123',post+'/photo/1']) {
    assert.equal(normalizeRecent({url}),null);
  }
  assert.equal(normalizeRecent({url:post,asset:'ext_tw_video/1?sig=private'}),null);
  assert.equal(validPlaybackSender(play,'https://www.youtube.com/'),true);
  assert.equal(validPlaybackSender(play,'https://youtube.com.evil/'),false);
  assert.equal(validPlaybackSender(play,bili),false);
});

test('elapsed viewing ignores stalls, seeks, pauses and navigation and honors playback speed',()=>{
  const a = {playing:true,key:'A',now:0,position:1,rate:2};
  const b = {...a,now:1000,position:3};
  assert.equal(watchDelta(a,b),1);
  assert.equal(watchDelta({...a,playing:false},b),0);
  for (const patch of [{seeking:true},{position:1},{position:100},{key:'B'},{now:6000}])
    assert.equal(watchDelta(a,{...b,...patch}),0);
  assert.equal(watchedEnough(14.99,30),false);
  assert.equal(watchedEnough(15,Infinity),true);
  assert.equal(watchedEnough(4.99,10),false);
  assert.equal(watchedEnough(5,10),true);
  assert.equal(watchedEnough(0,0),false);
  assert.equal(watchedEnough(0,null),false);
  assert.deepEqual(recordRecent([],{...play,watched_seconds:14}),[]);
});

test('same-session updates add only deltas even when interleaved, replays move to front, recent data is minimal',()=>{
  const first=recordRecent([],{...play,url:youtube+'&token=private',title:'Title https://media.test/s?private',
    headers:{Authorization:'private'},cookie:'private'},now);
  assert.ok(!JSON.stringify(first).includes('private'));
  let rows=recordRecent(first,{...play,sessionId:'b'},now+1);
  rows=recordRecent(rows,{...play,url:bili},now+2);
  assert.strictEqual(recordRecent(rows,play,now+3),rows);
  assert.equal(rows[0].site,'bilibili');
  rows=recordRecent(rows,{...play,watched_seconds:18.2},now+4);
  assert.equal(rows[0].site,'youtube');
  assert.equal(rows[0].play_count,2);
  assert.equal(rows[0].watched_seconds,33.2);
  assert.equal(rows[0].last_played_at,new Date(now+4).toISOString());
  assert.ok(!('_sessions' in listRecent(rows)[0]));
  assert.equal(rows.length,2);
});

test('limit, inclusive ranges, strict before and explicit clearing',()=>{
  let rows=[];
  for (let i=0;i<22;i++) rows=recordRecent(rows,{...play,url:youtube+i},now+i);
  assert.equal(rows.length,20);
  assert.equal(rows[19].url,youtube+2);
  rows=recordRecent(rows,{...play,url:post},now+22);
  assert.deepEqual(listRecent(rows,{since:now+20,until:new Date(now+21).toISOString()}).map(r=>r.url),[youtube+21,youtube+20]);
  assert.equal(listRecent(rows,{site:'x',limit:1}).length,1);
  assert.equal(listRecent(rows,{site:'youtube',since:null,until:null,limit:2})[0].url,youtube+21);
  assert.equal(clearRecent(rows,{site:'youtube',before:now+21}).length,2);
  assert.equal(clearRecent(rows,{site:'x'}).length,19);
  assert.equal(clearRecent(rows,{before:now+22}).length,1);
  assert.deepEqual(clearRecent(rows,{all:true}),[]);
  for (const bad of [{limit:0},{limit:21},{since:'oops'},{site:'bad'},{since:12,until:10}]) assert.throws(()=>listRecent(rows,bad));
  for (const bad of [{},{all:'true'},{all:true,site:'x'},{before:'bad'}]) assert.throws(()=>clearRecent(rows,bad));
});

test('X ignores timeline autoplay and replies, keeps clicked assets and explicit video number',()=>{
  const poster='https://pbs.twimg.com/ext_tw_video_thumb/456/pu/img/poster.jpg?s=secret';
  assert.equal(xPlaybackAsset(poster),'ext_tw_video/456');
  assert.equal(xPlaybackAsset('https://video.twimg.com/amplify_video/456/vid/file.mp4?private'),'amplify_video/456');
  assert.equal(xPlaybackAsset(poster.replace('.com/','.com.evil/')),null);
  const article={querySelector:q=>q==='time'?{closest:()=>({href:post})}:null,querySelectorAll:()=>[video]};
  const video={muted:true,volume:1,poster,closest:q=>q==='article'?article:null};
  const home='https://x.com/home';
  assert.equal(xPlaybackInfo(video,home),null);
  assert.equal(xPlaybackInfo(video,post+'4'),null);
  assert.equal(xPlaybackInfo(video,home,true).asset,'ext_tw_video/456');
  assert.equal(xPlaybackInfo(video,post+'/video/2').url,post+'/video/2');
  assert.equal(xPlaybackInfo(video,post+'?next=/video/9').url,post+'/video/1');
  video.muted=false;
  assert.equal(xPlaybackInfo(video,home).url,post+'/video/1');
  article.querySelectorAll=()=>[{},video];
  assert.equal(xPlaybackInfo(video,post).url,post+'/video/2');
  assert.equal(xPlaybackInfo(video,post+'/video/1'),null);
});

// Exercise the actual content script against synthetic DOM events without
// browser permissions, navigation, network access or a real browsing history.
const script = buildSync({entryPoints:['src/content.js'],bundle:true,write:false,format:'esm'}).outputFiles[0].text;
async function fixture(href, prefs={mcpEnabled:true}) {
  const listeners={}, reports=[];
  let update, millis=0, seq=0;
  const listen=(type,fn)=>{listeners[type]=fn;};
  class Video {
    isConnected=true; duration=100; currentTime=0; readyState=4; playbackRate=1;
    matches(){return !this.preview;}
    closest(q) {
      if (q.includes('.ad-showing')) return this.ad;
      return q.includes('#movie_player') || q.includes('#bilibili-player');
    }
  }
  const video=new Video();
  const window={addEventListener:listen};window.top=window;
  const document={title:'Title',visibilityState:'visible',querySelectorAll:()=>[],addEventListener:listen};
  const location={href};
  runInNewContext(script, {
    window,document,location,URL,HTMLVideoElement:Video,MutationObserver:class { observe(){} },
    performance:{now:()=>millis},crypto:{randomUUID:()=>String(++seq)},
    chrome:{extension:{},runtime:{onMessage:{addListener(){}},sendMessage:async m=>{reports.push(structuredClone(m));}},
      storage:{local:{get:async()=>prefs},onChanged:{addListener(fn){update=fn;}}}},
  });
  await new Promise(resolve=>setImmediate(resolve));
  function fire(type){listeners[type]({target:video,type});}
  function advance(seconds) {
    for (let i=0;i<seconds*4;i++) {
      millis+=250;
      video.currentTime+=0.25;
      fire('timeupdate');
    }
  }
  return {video,reports,document,location,fire,advance,change:(key,value)=>update({[key]:{newValue:value}},'local')};
}

test('main video counts only visible playback and flushes cumulative reports without timeupdate writes',async()=>{
  const {video,document,fire,advance,reports}=await fixture(youtube);
  video.preview=true; fire('playing'); advance(20);
  video.preview=false; fire('playing'); advance(10);
  video.ad=true; advance(25);
  video.ad=false; fire('playing');
  document.visibilityState='hidden'; fire('visibilitychange'); advance(60);
  document.visibilityState='visible'; fire('visibilitychange'); advance(4);
  assert.deepEqual(reports,[]);
  advance(1);
  assert.equal(reports.length,1);
  assert.equal(reports[0].play.watched_seconds,15);
  advance(8); fire('pause'); fire('pagehide');
  assert.equal(reports.length,2);
  assert.equal(reports[1].play.watched_seconds,23);
  assert.equal(reports[1].play.sessionId,reports[0].play.sessionId);
});

test('home previews and disabled history are ignored, reset drops pending time and SPA parts stay separate',async()=>{
  const {video,location,fire,advance,reports,change}=await fixture('https://www.bilibili.com/',{mcpEnabled:false});
  change('mcpEnabled',true);
  fire('playing'); advance(20);
  location.href=bili; change('historyEnabled',false); advance(20);
  change('historyEnabled',true); fire('playing'); advance(12);
  change('historyReset','after-clear'); fire('playing'); advance(8);
  location.href=bili+'?p=2'; fire('playing'); advance(8);
  assert.deepEqual(reports,[]);
  video.duration=20; advance(2);
  assert.equal(reports.length,1);
  assert.equal(reports[0].play.url,bili+'?p=2');
  assert.equal(reports[0].play.watched_seconds,10);
  assert.equal(reports[0].resetId,'after-clear');
});
