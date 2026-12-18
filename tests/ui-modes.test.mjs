import test from 'node:test';
import assert from 'node:assert/strict';
import { setImmediate } from 'node:timers/promises';
import '../src/preview.js';

// Exercise the actual popup handlers without launching a browser or native process.
class Element {
  children = [];
  dataset = {};
  classList = {toggle(){}, add(){}, remove(){}};
  append(...children){ this.children.push(...children); }
  prepend(child){ this.children.unshift(child); }
  replaceChildren(...children){ this.children=children; }
  setAttribute(key,value){ this[key]=value; }
  addEventListener(){}
  pause(){}
  all(){ return [this,...this.children.flatMap(child=>child.all())]; }
  querySelector(cls){ return this.all().find(child=>child.className===cls.slice(1)); }
}

test('popup routes each mode and shows native outputs without video actions on audio', async () => {
  const nodes=new Map(), calls=[];
  const get=selector=>{
    if(!nodes.has(selector))nodes.set(selector,new Element());
    return nodes.get(selector);
  };
  const url='https://www.youtube.com/watch?v=abc123';
  const media=[{id:'direct',type:'file',url:'https://example.org/test.mp4',title:'Direct'}];
  const jobs=[{id:'done',type:'native',mode:'audio_subtitles',status:'complete',title:'Demo',
    path:'/demo.m4a',paths:['/demo.m4a','/demo.zh.srt'],detail:'已保存音频和字幕'}];
  jobs.push({...jobs[0],id:'partial',paths:['/audio.m4a'],path:'/audio.m4a',detail:'此视频没有可用字幕'});
  Object.assign(globalThis,{
    window:new Element(),location:{search:'?tab=8'},setInterval(){},
    document:{createElement:()=>new Element(),querySelector:get,addEventListener(){}},
    IntersectionObserver:class {observe(){}},
    chrome:{tabs:{get:async()=>({id:8,url,title:'Demo'})}, runtime:{
      getManifest:()=>({version:'test'}),
      sendMessage:async m=>{
        calls.push(m);
        return {ok:true,value:({state:{media,jobs},mcpStatus:{},nativePreview:{qualities:[720]}})[m.type]};
      }
    }}
  });
  await import('../src/ui.js');
  await setImmediate();
  const [page,direct]=get('#media-list').children;
  const choose=(card,mode)=>{
    const input=card.all().find(el=>el.type==='radio'&&el.value===mode);
    input.checked=true; input.onchange();
  };
  const submit=card=>card.querySelector('.primary').onclick();
  assert.equal(page.all().find(el=>el.checked).value,'video');
  assert.equal(page.querySelector('.primary').textContent,'↓ 下载视频');
  for(const mode of ['audio','subtitles','audio_subtitles','video']){
    choose(page,mode);
    assert.equal(page.querySelector('.quality').hidden,mode!=='video');
    assert.equal(page.all().find(el=>el.dataset.setting==='format').hidden,mode!=='video');
    await submit(page);
    const request=calls.filter(m=>m.type==='nativeStart').at(-1);
    assert.deepEqual([request.mode,request.url,request.cookies],[mode,url,'none']);
  }
  await submit(direct);
  assert.equal(calls.find(m=>m.type==='start').mediaId,'direct');
  choose(direct,'audio');
  await submit(direct);
  assert.equal(calls.filter(m=>m.type==='nativeStart').at(-1).url,media[0].url);
  const outputs=get('#job-list').all();
  assert.deepEqual(outputs.filter(el=>el.className==='output-path').map(el=>el.textContent),jobs.flatMap(job=>job.paths));
  assert.ok(outputs.some(el=>el.textContent===jobs[0].detail));
  assert.ok(outputs.some(el=>el.textContent===jobs[1].detail));
  assert.ok(outputs.some(el=>el.textContent?.includes('仅音频已保存')));
  assert.ok(!outputs.some(el=>el.textContent==='转换为 MP4'));
});
