export const MODE_LABELS = Object.freeze({
  video: '视频', audio: '音频', subtitles: '字幕', audio_subtitles: '音频 + 字幕',
});

export function downloadMode(value = 'video') {
  if (typeof value !== 'string' || !Object.hasOwn(MODE_LABELS, value)) throw Error('无效的下载模式');
  return value;
}
