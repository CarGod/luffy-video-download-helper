import test from 'node:test';
import assert from 'node:assert/strict';
import { parsePlaylist, ivBytes, decryptSegment } from '../src/hls.js';
import { classify, filename, httpURL } from '../src/media.js';
const base='https://cdn.example/video/master.m3u8?token=secret';
test('classify manifests, raw files, and ignore fragments',()=>{assert.equal(classify(base),'hls');assert.equal(classify('https://x/v','video/mp4'),'file');assert.equal(classify('https://x/v.mpd'),'dash');assert.equal(classify('https://x/v.ts','video/mp2t'),null);assert.throws(()=>httpURL('file:///etc/passwd'));assert.throws(()=>httpURL('https://user:pass@example.com'));});
test('safe cross-platform filenames',()=>{
  assert.equal(filename('../bad/name.mp4'),'.._bad_name.mp4');
  assert.equal(filename('CON'),'Luffy video.mp4');
  assert.ok(!filename('a\n<b>?').includes('\n'));
  assert.equal(filename('知乎十周年全新品牌片发布：《有问题，就会有答案》'),'知乎十周年全新品牌片发布：《有问题，就会有答案》.mp4');
  assert.equal(filename('日本語・한국어：《テスト？》'),'日本語・한국어：《テスト？》.mp4');
  const sanitized=filename('标题/包含\\非法:字符*问号?引号"尖括号<>竖线|\n\t结束');
  assert.ok(sanitized.includes('标题') && sanitized.includes('结束'));
  assert.ok(!/[\u0000-\u001f\u007f<>:"/\\|?*]/.test(sanitized));
  const longName=filename('超长中文标题测试'.repeat(20));
  assert.ok(longName.startsWith('超长中文标题测试') && longName.endsWith('.mp4'));
  assert.ok(new TextEncoder().encode(longName).length <= 190);
});
test('master resolves variants and external audio',()=>{const p=parsePlaylist('#EXTM3U\n#EXT-X-MEDIA:TYPE=AUDIO,GROUP-ID="a",NAME="中文",DEFAULT=YES,URI="audio.m3u8"\n#EXT-X-STREAM-INF:BANDWIDTH=2000000,RESOLUTION=1920x1080,AUDIO="a"\nhigh.m3u8?sig=123\n#EXT-X-STREAM-INF:BANDWIDTH=500000,RESOLUTION=640x360\nlow.m3u8',base);assert.equal(p.variants[0].height,1080);assert.equal(p.variants[0].url,'https://cdn.example/video/high.m3u8?sig=123');assert.equal(p.variants[0].audios[0].url,'https://cdn.example/video/audio.m3u8');});
test('fMP4 map, ranges, sequence IV and key rotation',()=>{const p=parsePlaylist('#EXTM3U\n#EXT-X-TARGETDURATION:4\n#EXT-X-MEDIA-SEQUENCE:9\n#EXT-X-KEY:METHOD=AES-128,URI="key"\n#EXTINF:4,\na.ts\n#EXT-X-KEY:METHOD=NONE\n#EXTINF:3,\nb.ts\n#EXT-X-ENDLIST',base);assert.equal(p.duration,7);assert.equal(p.segments[0].encryption.iv[15],9);assert.equal(p.segments[1].encryption,null);const f=parsePlaylist('#EXTM3U\n#EXT-X-MAP:URI="init.mp4"\n#EXTINF:2,\n#EXT-X-BYTERANGE:10@0\na.m4s\n#EXTINF:2,\n#EXT-X-BYTERANGE:10\na.m4s\n#EXT-X-ENDLIST',base);assert.equal(f.segments[1].range.offset,10);assert.equal(f.segments[0].map.url,'https://cdn.example/video/init.mp4');});
test('reject live, invalid, DRM, SAMPLE-AES, unsafe URLs',()=>{for(const text of ['<html>login</html>','#EXTM3U\n#EXTINF:3,\na.ts','#EXTM3U\n#EXT-X-KEY:METHOD=SAMPLE-AES,URI="key"\n#EXTINF:3,\na.ts\n#EXT-X-ENDLIST','#EXTM3U\n#EXT-X-KEY:METHOD=AES-128,KEYFORMAT="com.apple.streamingkeydelivery",URI="key"\n#EXTINF:3,\na.ts\n#EXT-X-ENDLIST','#EXTM3U\n#EXTINF:3,\nfile:///etc/passwd\n#EXT-X-ENDLIST'])assert.throws(()=>parsePlaylist(text,base));});
test('AES-128 decrypt roundtrip and big-endian IV',async()=>{const bytes=new TextEncoder().encode('A real encrypted test payload.');const key=crypto.getRandomValues(new Uint8Array(16));const iv=ivBytes(null,65537);assert.equal(iv[13],1);assert.equal(iv[15],1);const imported=await crypto.subtle.importKey('raw',key,'AES-CBC',false,['encrypt']);const encrypted=await crypto.subtle.encrypt({name:'AES-CBC',iv},imported,bytes);assert.deepEqual(await decryptSegment(encrypted,key,iv),bytes);});

test('reject implicit byte ranges across different resources',()=>{assert.throws(()=>parsePlaylist('#EXTM3U\n#EXTINF:2,\n#EXT-X-BYTERANGE:10@0\na.ts\n#EXTINF:2,\n#EXT-X-BYTERANGE:10\nb.ts\n#EXT-X-ENDLIST',base));});
