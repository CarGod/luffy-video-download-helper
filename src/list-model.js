export function isBilibiliVideo(value) {
  try {
    const u = new URL(value);
    return ['http:', 'https:'].includes(u.protocol) && !u.username && !u.password && !u.port &&
      ['www.bilibili.com', 'bilibili.com', 'm.bilibili.com'].includes(u.hostname) &&
      /^\/video\/(?:BV[A-Za-z0-9]{10}|av[1-9]\d*)\/?$/.test(u.pathname);
  } catch { return false; }
}

export function pageVideo(tab) {
  if (tab?.incognito) return null;
  try {
    const u = new URL(tab?.url);
    let valid = false;
    if (['youtube.com','www.youtube.com','m.youtube.com'].includes(u.hostname))
      valid = (u.pathname === '/watch' && !!u.searchParams.get('v')) || /^\/(shorts|live)\/[\w-]+/.test(u.pathname);
    else if (u.hostname === 'youtu.be') valid = /^\/[\w-]+$/.test(u.pathname);
    else if (['x.com','www.x.com','twitter.com','www.twitter.com'].includes(u.hostname))
      valid = /^\/[^/]+\/status\/\d+/.test(u.pathname);
    else valid = isBilibiliVideo(u);
    if (!valid) return null;
    return {id:`page:${u.href}`,url:u.href,title:tab.title||'当前视频',type:'page'};
  } catch { return null; }
}

export function videoList(media, tab) {
  const current = pageVideo(tab);
  if (!current) return media;
  // Bilibili preloads recommendations and individual DASH tracks. Only the
  // page identifies the selected part and its matching audio and subtitles.
  if (isBilibiliVideo(current.url)) return [current];
  return [current, ...media.filter(m => m.url !== current.url)];
}
