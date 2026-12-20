import test from 'node:test';
import assert from 'node:assert/strict';
import { setImmediate } from 'node:timers/promises';
import '../src/preview.js';

// Exercise the actual popup handlers without launching a browser or native process.
class Element {
  children = [];
  dataset = {};
  classList = {toggle(){}, add(){}, remove(){}};
  append(...children){ for(const child of children)child.parent=this;this.children.push(...children); }
  prepend(child){ child.parent=this;this.children.unshift(child); }
  replaceWith(child){
    child.parent=this.parent;
    this.parent.children.splice(this.parent.children.indexOf(this),1,child);
  }
  replaceChildren(...children){ this.children=children; }
  setAttribute(key,value){ this[key]=value; }
  addEventListener(){}
  pause(){}
  all(){ return [this,...this.children.flatMap(child=>child.all())]; }
  querySelector(cls){ return this.all().find(child=>child.className===cls.slice(1)); }
}

async function popup(url,media,jobs=[]){
  const nodes=new Map(), calls=[];
  const history={enabled:true,count:2};
  const get=selector=>{
    if(!nodes.has(selector))nodes.set(selector,new Element());
    return nodes.get(selector);
  };
  Object.assign(globalThis,{
    window:new Element(),location:{search:'?tab=8'},setInterval(){},
    document:{createElement:()=>new Element(),querySelector:get,addEventListener(){}},
    IntersectionObserver:class {observe(){}},
    chrome:{tabs:{get:async()=>({id:8,url,title:'Demo'})}, runtime:{
      getManifest:()=>({version:'test'}),
      sendMessage:async m=>{
        calls.push(m);
        if(m.type==='historySetEnabled')history.enabled=m.enabled;
        if(m.type==='clearRecent')history.count=0;
        if(m.type.startsWith('history'))return {ok:true,value:{...history}};
        if(m.type==='checkUpdates')return {ok:true,value:{available:true,version:'1.2.3',
          url:'https://github.com/CarGod/luffy-video-download-helper/releases/tag/v1.2.3',notes:'<b>news</b>'}};
        return {ok:true,value:({state:{media,jobs},mcpStatus:{},nativePreview:{qualities:[720]},
          inspect:{kind:'master',variants:[{height:720,index:0,bandwidth:1000000}]}})[m.type]};
      }
    }}
  });
  await import('../src/ui.js?tab='+encodeURIComponent(url));
  await setImmediate();
  const choose=(card,mode)=>{
    const radios=card.all().filter(el=>el.type==='radio');
    const input=radios.find(el=>el.value===mode);
    for(const radio of radios)radio.checked=false;
    input.checked=true; input.onchange();
  };
  const submit=async card=>{
    const button=card.querySelector('.primary');
    assert.equal(button.disabled,false);
    const before=calls.length;
    await button.onclick();
    const requests=calls.slice(before).filter(m=>['start','nativeStart'].includes(m.type));
    assert.equal(requests.length,1);
    get('#media-tab').onclick();
    return requests[0];
  };
  return {get,calls,cards:get('#media-list').children,choose,submit,outputs:get('#job-list').all()};
}

test('YouTube popup routes all four modes and shows partial results without video actions on audio', async () => {
  const url='https://www.youtube.com/watch?v=abc123';
  const media=[{id:'direct',type:'file',url:'https://example.org/test.mp4',title:'Direct'}];
  const jobs=[{id:'done',type:'native',mode:'audio_subtitles',status:'complete',title:'Demo',
    path:'/demo.m4a',paths:['/demo.m4a','/demo.zh.srt'],detail:'已保存音频和字幕'}];
  jobs.push({...jobs[0],id:'partial',paths:['/audio.m4a'],path:'/audio.m4a',detail:'此视频没有可用字幕'});
  jobs.push({id:'limited',type:'native',mode:'subtitles',status:'error',title:'Demo',error:'字幕请求被限流，请稍后重试'});
  const {cards:[page,direct],choose,submit,outputs}=await popup(url,media,jobs);
  assert.equal(page.all().find(el=>el.checked).value,'video');
  assert.equal(page.querySelector('.primary').textContent,'↓ 下载视频');
  for(const mode of ['audio','subtitles','audio_subtitles','video']){
    choose(page,mode);
    assert.equal(page.querySelector('.quality').hidden,mode!=='video');
    assert.equal(page.all().find(el=>el.dataset.setting==='format').hidden,mode!=='video');
    const request=await submit(page);
    assert.equal(request.type,'nativeStart');
    assert.deepEqual([request.mode,request.url,request.cookies],[mode,url,'none']);
  }
  assert.equal((await submit(direct)).mediaId,'direct');
  choose(direct,'audio');
  assert.equal((await submit(direct)).url,media[0].url);
  assert.deepEqual(outputs.filter(el=>el.className==='output-path').map(el=>el.textContent),jobs.flatMap(job=>job.paths||[]));
  assert.ok(outputs.some(el=>el.textContent===jobs[0].detail));
  assert.ok(outputs.some(el=>el.textContent===jobs[1].detail));
  assert.ok(outputs.some(el=>el.textContent===jobs[2].error));
  assert.ok(outputs.some(el=>el.textContent?.includes('仅音频已保存')));
  assert.ok(!outputs.some(el=>el.textContent==='转换为 MP4'));
});

test('X post, HLS and MP4 cards offer independent four-mode choices and keep existing video routes', async () => {
  const url='https://x.com/author/status/123';
  const media=[
    {id:'hls',type:'hls',url:'https://video.twimg.com/amplify_video/456/pl/master.m3u8',title:'Stream'},
    {id:'mp4',type:'file',url:'https://video.twimg.com/ext_tw_video/789/pu/vid/1280x720/full.mp4',title:'File'},
  ];
  const {cards,choose,submit}=await popup(url,media);
  assert.equal(cards.length,3);
  const radioNames=new Set();
  for(const [index,card] of cards.entries()){
    const item=media[index-1];
    const radios=card.all().filter(el=>el.type==='radio');
    assert.deepEqual(radios.map(input=>input.value),['video','audio','subtitles','audio_subtitles']);
    assert.equal(radios.find(input=>input.checked).value,'video');
    radioNames.add(radios[0].name);
    const initial=await submit(card);
    if(item){
      assert.equal(initial.type,'start');
      assert.equal(initial.mediaId,item.id);
    }else{
      assert.equal(initial.type,'nativeStart');
      assert.equal(initial.url,url);
      assert.equal(initial.mode,'video');
    }
    for(const mode of ['audio','subtitles','audio_subtitles']){
      choose(card,mode);
      const request=await submit(card);
      assert.deepEqual([request.type,request.tabId,request.mode,request.url,request.cookies],
        ['nativeStart',8,mode,item?.url||url,'none']);
    }
  }
  assert.equal(radioNames.size,3);
});

test('history and release controls work without the native helper',async()=>{
  const {get,calls}=await popup('https://example.org/settings',[]);
  assert.equal(get('#release').hidden,false);
  assert.equal(get('#release-notes').textContent,'<b>news</b>');
  assert.match(get('#release-link').href,/\/tag\/v1\.2\.3$/);
  get('#release').scrollIntoView=()=>{};
  await get('#check-updates').onclick();
  assert.deepEqual(calls.filter(m=>m.type==='checkUpdates').map(m=>m.force),[false,true]);
  get('#mcp-tab').onclick();
  await setImmediate();
  const toggle=get('#history-toggle');
  assert.equal(toggle.checked,true);
  toggle.checked=false;
  await toggle.onchange();
  assert.equal(calls.at(-1).type,'historySetEnabled');
  assert.equal(calls.at(-1).enabled,false);
  window.confirm=()=>false;
  await get('#history-clear').onclick();
  assert.equal(calls.some(m=>m.type==='clearRecent'),false);
  window.confirm=()=>true;
  await get('#history-clear').onclick();
  assert.equal(calls.find(m=>m.type==='clearRecent').all,true);
  assert.match(get('#history-status').textContent,/0 条/);
});
