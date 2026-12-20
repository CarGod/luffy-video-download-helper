// Only release metadata is fetched here. No profile information or credentials.
const REPO = 'CarGod/luffy-video-download-helper';
const API = `https://api.github.com/repos/${REPO}/releases/latest`;
const ALARM = 'luffy-release-check';
const HOURS = 12;
const VERSION = /^(?:0|[1-9]\d{0,4})(?:\.(?:0|[1-9]\d{0,4})){2}$/;

export function newerVersion(candidate, current) {
  if (!VERSION.test(candidate) || !VERSION.test(current)) return false;
  const a = candidate.split('.').map(Number), b = current.split('.').map(Number);
  const i = a.findIndex((value, index) => value !== b[index]);
  return i >= 0 && a[i] > b[i];
}

function releaseInfo(release) {
  const tag = release?.tag_name;
  if (release?.draft || release?.prerelease || typeof tag !== 'string' ||
      !tag.startsWith('v') || !VERSION.test(tag.slice(1))) throw Error('无效的正式版');
  const notes = String(release.body || release.name || '').trim()
    .replace(/^#{1,6}\s+/gm, '').slice(0, 240);
  return {version:tag.slice(1), notes};
}

let pending;
async function readRelease(chrome, force) {
  const {releaseCache: cached} = await chrome.storage.local.get('releaseCache');
  const now = Date.now();
  const seconds = cached?.error ? 900 : HOURS * 3600;
  let result = cached;
  if (force || !cached || !(now >= cached.at && now - cached.at < seconds * 1000)) {
    try {
      const response = await fetch(API, {
        credentials:'omit', redirect:'error', referrerPolicy:'no-referrer', cache:'no-store',
        signal:AbortSignal.timeout(10000), headers:{Accept:'application/vnd.github+json'}
      });
      if (!response.ok) throw Error('无法连接 GitHub');
      result = {...releaseInfo(await response.json()), at:now};
    } catch {
      // Keep a known update visible while offline. Back off on automatic retries.
      result = {...cached, at:now, error:'未能检查更新，请稍后重试'};
    }
    await chrome.storage.local.set({releaseCache:result});
  }
  const {version, notes, error} = result;
  const available = newerVersion(version, chrome.runtime.getManifest().version);
  return {version, notes, error, available,
    url:available ? `https://github.com/${REPO}/releases/tag/v${version}` : null};
}

export function checkUpdates(chrome, force = false) {
  pending ??= readRelease(chrome, force).finally(() => { pending = null; });
  return pending;
}

export function setupUpdates(chrome) {
  const run = () => checkUpdates(chrome).catch(() => {});
  chrome.alarms.onAlarm.addListener(alarm => {
    if (alarm.name === ALARM) void run();
  });
  // A service worker can wake many times a day. Don't reset the timer on wake.
  chrome.alarms.get(ALARM).then(alarm => {
    if (!alarm) return chrome.alarms.create(ALARM, {periodInMinutes:HOURS * 60});
  }).catch(() => {});
  void run();
}
