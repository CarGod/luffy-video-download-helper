// Only permanent page identifiers belong in local history. In particular, never
// copy a network capture, query string, or arbitrary fields from a message.
const hosts = new Map([
  ...['youtube.com','www.youtube.com','m.youtube.com'].map(h => [h,'youtube']),
  ...['bilibili.com','www.bilibili.com','m.bilibili.com'].map(h => [h,'bilibili']),
  ...['x.com','www.x.com','twitter.com','www.twitter.com'].map(h => [h,'x']),
]);
const limit = 20;

export function playbackSite(value) {
  try {
    const u = new URL(value);
    if (u.protocol === 'https:' && !u.username && !u.password && !u.port) return hosts.get(u.hostname);
  } catch {}
}

// A SPA may already have changed its path before a final report is delivered.
export function validPlaybackSender(play, senderUrl) {
  const site = playbackSite(senderUrl);
  return !!site && normalizeRecent(play)?.site === site;
}

export function normalizeRecent(play) {
  const site = playbackSite(play?.url);
  if (!site) return null;
  const u = new URL(play.url);
  if (site === 'youtube') {
    const shorts = u.pathname.match(/^\/shorts\/([\w-]{1,64})\/?$/);
    const id = shorts?.[1] || (u.pathname === '/watch' && u.searchParams.get('v'));
    if (!id || !/^[\w-]{1,64}$/.test(id)) return null;
    const url = 'https://www.youtube.com/' + (shorts ? 'shorts/' : 'watch?v=') + id;
    return {site, recent_id:'yt:' + id, url};
  }
  if (site === 'bilibili') {
    const bv = u.pathname.match(/^\/video\/(BV[A-Za-z0-9]{10})\/?$/)?.[1];
    const part = u.searchParams.get('p') ?? '1';
    if (!bv || !/^[1-9]\d{0,5}$/.test(part)) return null;
    return {site, recent_id:`bili:${bv}:p${part}`, url:`https://www.bilibili.com/video/${bv}?p=${part}`};
  }
  const post = u.pathname.match(/^\/(\w{1,32})\/status\/(\d{1,24})(?:\/video\/([1-9]\d?))?\/?$/);
  if (!post) return null;
  const [, author, id, index='1'] = post;
  const asset = play.asset;
  if (asset != null && (typeof asset !== 'string' || !/^(?:ext_tw_video|amplify_video|tweet_video)\/\d{1,24}$/.test(asset))) return null;
  return {site, recent_id:`x:${id}:${asset || 'video/' + index}`,
    url:`https://x.com/${author}/status/${id}/video/${index}`, ...(asset ? {asset} : {})};
}

export function watchedEnough(seconds, duration) {
  return Number.isFinite(seconds) && (seconds >= 15 ||
    (Number.isFinite(duration) && duration > 0 && seconds >= duration / 2));
}

export function recordRecent(records, play, now=Date.now()) {
  const video = normalizeRecent(play);
  if (!video) return records;
  const {sessionId, watched_seconds:seconds, duration} = play;
  if (typeof sessionId !== 'string' || !/^[\w-]{1,64}$/.test(sessionId) ||
      !watchedEnough(seconds, duration) || seconds > Number.MAX_SAFE_INTEGER / 1000) return records;
  const previous = records.find(r => r.recent_id === video.recent_id);
  // Interleaved reports from two tabs must not count as repeated plays.
  const sessions = previous?._sessions || [];
  const last = sessions.find(s => s.id === sessionId);
  const delta = seconds - (last?.seconds || 0);
  if (delta <= 0) return records;
  const title = typeof play.title === 'string' ? play.title.replace(/https?:\/\/\S+/gi, '')
    .replace(/[\u0000-\u001f\u007f]+/g,' ').trim().slice(0,256) : '';
  const item = {...video, title:title || previous?.title || video.recent_id,
    duration:Number.isFinite(duration) && duration > 0 ? duration : null,
    watched_seconds:Math.round(((previous?.watched_seconds || 0) + delta) * 1000) / 1000,
    play_count:(previous?.play_count || 0) + (last ? 0 : 1),
    last_played_at:new Date(now).toISOString(),
    _sessions:[{id:sessionId, seconds}, ...sessions.filter(s => s !== last)].slice(0,8)};
  return [item, ...records.filter(r => r.recent_id !== video.recent_id)].slice(0,limit);
}

function timestamp(value, fallback) {
  if (value == null) return fallback;
  const t = Number.isInteger(value) ? value
    : typeof value === 'string' && /^\d{4}-\d\d-\d\d(?:[Tt ].+)?$/.test(value) ? Date.parse(value) : NaN;
  if (!Number.isFinite(new Date(t).getTime())) throw Error('时间须为 ISO 日期或时间戳');
  return t;
}
function siteFilter(site) {
  if (site == null) return null;
  if (!['youtube','bilibili','x'].includes(site)) throw Error('无效站点');
  return site;
}

export function listRecent(records, filters={}) {
  const site = siteFilter(filters?.site);
  const since = timestamp(filters?.since, -Infinity), until = timestamp(filters?.until, Infinity);
  const n = filters?.limit ?? limit;
  if (!Number.isInteger(n) || n < 1 || n > limit) throw Error('limit 须为 1 到 20 的整数');
  if (since > until) throw Error('since 不能晚于 until');
  return records.filter(r => {
    const t = Date.parse(r.last_played_at);
    return (!site || r.site === site) && t >= since && t <= until;
  }).slice(0,n).map(({_sessions, ...item}) => item);
}

export function clearRecent(records, filters={}) {
  const site = siteFilter(filters?.site);
  const before = timestamp(filters?.before, Infinity);
  if (filters?.all === true) {
    if (site || filters.before != null) throw Error('全量清空不能同时使用筛选条件');
    return [];
  }
  if (!site && filters?.before == null) throw Error('需要指定 site、before 或 all:true');
  return records.filter(r => (site && r.site !== site) || Date.parse(r.last_played_at) >= before);
}

// Count wall time, capped by genuine media progress. Seeks, stalls, hidden
// tabs and intervals across player/page changes cannot advance the clock.
export function watchDelta(previous, current) {
  if (!previous?.playing || current.seeking || previous.key !== current.key) return 0;
  const elapsed = (current.now - previous.now) / 1000;
  const played = (current.position - previous.position) / previous.rate;
  if (!(played > 0 && elapsed > 0) || elapsed > 5 || played > elapsed + 1) return 0;
  return Math.min(elapsed, played);
}
