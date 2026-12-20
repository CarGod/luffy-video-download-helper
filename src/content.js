import { normalizeRecent, playbackSite, watchDelta, watchedEnough } from './recent.js';
import { xPlaybackInfo } from './page-media.js';

const seen = new Set();
function scan() {
  const pending = [];
  for (const el of document.querySelectorAll('video, audio, video source, audio source')) {
    const url = el.currentSrc || el.src;
    if (!url || !/^https?:/.test(url) || seen.has(url)) continue;
    seen.add(url);
    pending.push(chrome.runtime.sendMessage({target:'background', type:'discovered', url, title:document.title, page:location.href,poster:el.poster||el.parentElement?.poster,duration:Number.isFinite(el.duration)?el.duration:undefined}).catch(()=>{}));
  }
  return Promise.all(pending);
}
scan();
document.addEventListener('loadedmetadata',scan,true);
let timer;
new MutationObserver(()=>{clearTimeout(timer);timer=setTimeout(scan,400);}).observe(document.documentElement,{subtree:true,childList:true,attributes:true,attributeFilter:['src']});
chrome.runtime.onMessage.addListener((m,sender,respond)=>{if(m.type==='scan'){seen.clear();scan().then(()=>respond({ok:true}));return true;}});

const site = playbackSite(location.href);
if (site && window === window.top && !chrome.extension?.inIncognitoContext) trackPlayback(site);

function trackPlayback(site) {
  let settings = {}, enabled = false;
  const active = new Map();
  let interactions = new WeakMap();
  function configure(changes, reset=false) {
    settings = {...settings, ...changes};
    enabled = (settings.historyEnabled ?? settings.mcpEnabled) === true;
    if (!enabled || reset) { active.clear(); interactions = new WeakMap(); }
  }
  const keys = ['historyEnabled','mcpEnabled','historyReset'];
  chrome.storage.local.get(keys).then(initial => configure({...initial, ...settings})).catch(()=>{});
  chrome.storage.onChanged.addListener((changes, area) => {
    if (area !== 'local') return;
    const patch = {};
    for (const key of keys) if (key in changes) patch[key] = changes[key].newValue;
    configure(patch, 'historyReset' in changes);
  });

  if (site === 'x') document.addEventListener('click', event => {
    if (!enabled || !event.isTrusted) return;
    const player = event.target.closest('[data-testid="videoComponent"], [data-testid="videoPlayer"], video');
    const video = player?.matches('video') ? player : player?.querySelector('video');
    if (video) interactions.set(video, xPlaybackInfo(video, location.href, true)?.url);
  }, true);

  function identify(video) {
    let info = {url:location.href, title:document.title};
    if (site === 'youtube') {
      if (!video.matches('video.html5-main-video') ||
          !video.closest('#movie_player, #shorts-player, ytd-reel-video-renderer[is-active]') ||
          video.closest('ytd-reel-video-renderer:not([is-active]), .ad-showing, .ad-interrupting')) return null;
    } else if (site === 'bilibili') {
      if (!video.closest('#bilibili-player, .bpx-player-video-wrap, .bilibili-player-video-wrap') ||
          video.closest('.bpx-player-adv, .bilibili-player-video-adv')) return null;
    } else {
      const clicked = interactions.get(video);
      info = xPlaybackInfo(video, location.href, !!clicked);
      if (clicked && info?.url !== clicked) {
        interactions.delete(video);
        info = xPlaybackInfo(video, location.href);
      }
    }
    const identity = normalizeRecent(info);
    return identity && {...identity, title:info.title};
  }

  function report(state, flush) {
    const {play, sent} = state;
    if (!watchedEnough(play.watched_seconds, play.duration)) return;
    const delta = play.watched_seconds - sent;
    if (delta <= 0 || (sent && delta < (flush ? 0.5 : 30))) return;
    state.sent = play.watched_seconds;
    chrome.runtime.sendMessage({target:'background',type:'recordRecent',play,resetId:settings.historyReset}).catch(()=>{});
  }

  function observe(video, type) {
    if (!enabled || !(video instanceof HTMLVideoElement)) return;
    let state = active.get(video);
    const info = identify(video);
    if (!info || type === 'emptied' || !video.isConnected) {
      if (state) {
        report(state, true);
        state.sample = null;
        if (!video.isConnected) active.delete(video);
      }
      return;
    }
    if (state && state.play.recent_id !== info.recent_id) {
      report(state, true);
      active.delete(video);
      state = null;
    }
    const playing = !video.paused && !video.ended && !video.seeking && video.readyState >= 2 &&
      document.visibilityState === 'visible' && !['waiting','pause','pagehide','ended','seeking'].includes(type);
    if (!state) {
      if (!playing) return;
      state = {play:{...info,sessionId:crypto.randomUUID(),watched_seconds:0}, sent:0};
      active.set(video, state);
    }
    const sample = {key:info.recent_id, now:performance.now(), position:video.currentTime,
      rate:video.playbackRate, playing, seeking:video.seeking || type === 'seeking'};
    state.play.watched_seconds += watchDelta(state.sample, sample);
    state.play.duration = Number.isFinite(video.duration) ? video.duration : null;
    state.play.title = info.title;
    state.sample = sample;
    report(state, !playing);
    if (type === 'ended') active.delete(video);
  }

  for (const type of ['playing','timeupdate','pause','waiting','seeking','seeked','ended','emptied','ratechange']) {
    document.addEventListener(type, event => observe(event.target, type), true);
  }
  function flush(event) {
    for (const video of active.keys()) observe(video, event.type);
  }
  document.addEventListener('visibilitychange', flush);
  window.addEventListener('pagehide', flush);
  // Virtualized feeds remove playing elements without necessarily firing pause.
  new MutationObserver(() => {
    for (const [video, state] of active) if (!video.isConnected) {
      report(state, true);
      active.delete(video);
    }
  }).observe(document.documentElement,{subtree:true,childList:true});
}
