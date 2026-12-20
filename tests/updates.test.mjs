import test from 'node:test';
import assert from 'node:assert/strict';
import {setImmediate} from 'node:timers/promises';
import {checkUpdates,newerVersion,setupUpdates} from '../src/updates.js';

function mockBrowser(){
  const cache={},alarms=[];
  const chrome={
    runtime:{getManifest:()=>({version:'0.6.0'})},
    storage:{local:{get:async()=>cache,set:async value=>Object.assign(cache,value)}},
    alarms:{
      get:async name=>alarms.find(a=>a.name===name),
      create:async(name,options)=>alarms.push({name,...options}),
      onAlarm:{addListener(fn){this.fire=fn;}}
    }
  };
  return {chrome,cache,alarms};
}
const release={tag_name:'v0.10.0',body:'## Improvements\n'+'.'.repeat(500),html_url:'https://example.org/'};
const respond=data=>({ok:true,json:async()=>data});

test('stable versions compare numerically and reject malformed tags',()=>{
  for(const version of ['0.6.1','0.10.0','1.0.0'])assert.ok(newerVersion(version,'0.6.0'));
  for(const version of ['0.5.12','0.6.0','1.1','v0.7.0','1.0.1-rc','1.0.0/example','01.0.0'])
    assert.equal(newerVersion(version,'0.6.0'),false);
});

test('scheduled and popup checks share one anonymous request and 12h cache, manual bypasses cache',async t=>{
  const {chrome,cache,alarms}=mockBrowser();
  const calls=t.mock.method(globalThis,'fetch',async()=>respond(release));
  setupUpdates(chrome);
  const update=await checkUpdates(chrome);
  assert.ok(update.available);
  assert.equal(update.url,'https://github.com/CarGod/luffy-video-download-helper/releases/tag/v0.10.0');
  assert.equal(update.notes.length,240);
  assert.equal(alarms[0].periodInMinutes,720);
  const [url,options]=calls.mock.calls[0].arguments;
  assert.equal(url,'https://api.github.com/repos/CarGod/luffy-video-download-helper/releases/latest');
  assert.equal(options.credentials,'omit');
  assert.equal(options.redirect,'error');
  assert.deepEqual(options.headers,{Accept:'application/vnd.github+json'});
  await checkUpdates(chrome);
  assert.equal(calls.mock.callCount(),1);
  await checkUpdates(chrome,true);
  assert.equal(calls.mock.callCount(),2);
  cache.releaseCache.at-=12*3600*1000;
  chrome.alarms.onAlarm.fire(alarms[0]);
  await setImmediate();
  assert.equal(calls.mock.callCount(),3);
  chrome.runtime.getManifest=()=>({version:'0.10.0'});
  assert.equal((await checkUpdates(chrome)).available,false);
});

test('malformed and preview releases cannot provide an update or inject a URL',async t=>{
  let response;
  t.mock.method(globalThis,'fetch',async()=>respond(response));
  for(response of [{...release,draft:true},{...release,prerelease:true},{...release,tag_name:'v0.11.0/../'}]){
    const result=await checkUpdates(mockBrowser().chrome);
    assert.ok(result.error);
    assert.equal(result.available,false);
    assert.equal(result.url,null);
  }
});

test('API failure backs off and preserves prior update',async t=>{
  const {chrome}=mockBrowser();
  const calls=t.mock.method(globalThis,'fetch',async()=>respond(release));
  await checkUpdates(chrome);
  calls.mock.mockImplementation(async()=>({ok:false,status:403}));
  const result=await checkUpdates(chrome,true);
  assert.ok(result.error);
  assert.ok(result.available);
  assert.deepEqual(await checkUpdates(chrome),result);
  assert.equal(calls.mock.callCount(),2);
});
