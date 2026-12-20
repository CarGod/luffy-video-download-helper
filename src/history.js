import {clearRecent, listRecent, normalizeRecent, recordRecent, validPlaybackSender} from './recent.js';

// A single queue prevents parallel reports from overwriting each other or undoing a clear.
export function createHistory(local) {
  let queue = Promise.resolve();
  return function history(message, sender) {
    const work = queue.then(async () => {
      const settings = await local.get(['mcpEnabled','historyEnabled','recentVideos','historyReset']);
      const enabled = (settings.historyEnabled ?? settings.mcpEnabled) === true;
      const records = settings.recentVideos ?? [];
      switch (message.type) {
        case 'historyStatus':
          return {enabled, count:records.length};
        case 'historySetEnabled':
          if (typeof message.enabled !== 'boolean') throw Error('无效的播放历史开关');
          await local.set({historyEnabled:message.enabled, historyReset:crypto.randomUUID()});
          return {enabled:message.enabled, count:records.length};
        case 'recordRecent': {
          if (!enabled || message.resetId !== settings.historyReset || !sender?.tab || sender.tab.incognito || sender.frameId !== 0 ||
              !validPlaybackSender(message.play, sender.url)) return;
          const next = recordRecent(records, message.play);
          if (next !== records) await local.set({recentVideos:next});
          return;
        }
        case 'recent':
          return {videos:listRecent(records, message)};
        case 'clearRecent': {
          const next = clearRecent(records, message);
          await local.set({recentVideos:next, historyReset:crypto.randomUUID()});
          return {cleared:records.length-next.length, count:next.length};
        }
        case 'lookup': {
          const record = records.find(r => r.recent_id === message.recentId);
          const source = record && normalizeRecent(record);
          if (!source || source.recent_id !== message.recentId) throw Error('该播放记录已失效，请重新查询最近播放');
          return {url:source.url, ...(source.asset ? {xAsset:source.asset} : {}), title:record.title};
        }
        default: throw Error('未知的播放记录操作');
      }
    });
    queue = work.catch(()=>{});
    return work;
  };
}

// An explicit off-page URL can only point at a supported site page. Rebuild
// its canonical URL to strip credentials, tracking parameters and fragments.
export function subtitlePage(value) {
  const url = new URL(value);
  if (url.protocol !== 'https:' || url.port || url.username || url.password) throw Error('请提供支持的视频页 HTTPS 地址');
  if (url.hostname === 'youtu.be' && /^\/[\w-]+$/.test(url.pathname)) {
    return 'https://www.youtube.com/watch?v=' + url.pathname.slice(1);
  }
  const page = normalizeRecent({url:value});
  if (!page) throw Error('仅支持 YouTube、B 站 BV 或 X 视频页');
  return page.url;
}
