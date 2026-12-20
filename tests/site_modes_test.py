"""Exercise native jobs with offline YouTube and X extractor results."""
import importlib.util
import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest
from unittest.mock import patch


spec = importlib.util.spec_from_file_location('host', Path(__file__).resolve().parents[1] / 'native/host.py')
host = importlib.util.module_from_spec(spec)
spec.loader.exec_module(host)
YOUTUBE = 'https://www.youtube.com/watch?v=offline1234'
X = 'https://x.com/example/status/123456789'

# Replace site extraction with local metadata in the child. The real worker
# still selects captions, processes yt-dlp's output and runs FFmpeg.
WORKER = """
import sys, yt_dlp, urllib.parse
import yt_dlp.downloader.hls
# The stock HLS resolver rejects file: parents even with --enable-file-urls.
yt_dlp.downloader.hls.urljoin = urllib.parse.urljoin
from yt_dlp.utils import DownloadError
sys.path.insert(0, sys.argv[1])
import host

info = sys.argv[2]
yt_dlp.YoutubeDL.download = lambda self, urls: self.download_with_info_file(info)
if sys.argv[3] == 'linked':
    from yt_dlp.extractor.twitter import TwitterIE
    def extract(self, url):
        assert url == 'https://x.com/example/status/123456789'
        _, subs = self._extract_variant_formats({
            'content_type': 'text/vtt', 'language': 'en',
            'url': 'https://video.twimg.com/amplify_video/456/captions.vtt'
        }, 'test')
        subs['en'][0]['data'] = 'WEBVTT\\n\\n00:00:00.000 --> 00:00:00.800\\nMatched CC\\n'
        return {'entries': [
            {'formats': [{'url': 'https://video.twimg.com/amplify_video/457/v.mp4'}], 'subtitles': {}},
            {'formats': [{'manifest_url': 'https://video.twimg.com/amplify_video/456/pl/master.m3u8'}],
             'subtitles': subs}]}
    TwitterIE.extract = extract
if sys.argv[3] == 'limited':
    original = yt_dlp.YoutubeDL.dl
    def dl(self, *args, **kwargs):
        if kwargs.get('subtitle'):
            raise DownloadError('HTTP Error 429: Too Many Requests (private-fixture-url)')
        return original(self, *args, **kwargs)
    yt_dlp.YoutubeDL.dl = dl
sys.exit(host.media_worker(sys.argv[4:]))
"""


def vtt(text):
    return [{'ext': 'vtt', 'data': f'WEBVTT\n\n00:00:00.000 --> 00:00:00.800\n{text}\n'}]


@unittest.skipUnless(importlib.util.find_spec('yt_dlp'), 'Requires the native helper virtual environment')
class SiteModeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from yt_dlp.version import __version__
        if __version__ < '2025.11':
            raise unittest.SkipTest('Requires yt-dlp JS runtime support')
        directory = tempfile.TemporaryDirectory(prefix='luffy-site-')
        cls.addClassCleanup(directory.cleanup)
        cls.root = Path(directory.name)
        muxed, video, audio = [cls.root / name for name in ('tweet.mp4', 'video.mp4', 'audio.webm')]
        subprocess.run([
            'ffmpeg', '-v', 'error', '-nostdin', '-f', 'lavfi', '-i', 'testsrc2=size=160x90:rate=12:duration=1',
            '-f', 'lavfi', '-i', 'sine=frequency=440:duration=1',
            '-map', '0:v', '-map', '1:a', '-c:v', 'libx264', '-c:a', 'aac', str(muxed),
            '-map', '0:v', '-c:v', 'libx264', str(video), '-map', '1:a', '-c:a', 'libopus', str(audio)
        ], check=True)
        cls.formats = {
            YOUTUBE: [
                {'format_id': '137', 'url': video.as_uri(), 'ext': 'mp4', 'vcodec': 'h264', 'acodec': 'none'},
                {'format_id': '251', 'url': audio.as_uri(), 'ext': 'webm', 'vcodec': 'none', 'acodec': 'opus'},
            ],
            X: [{'format_id': 'http', 'url': muxed.as_uri(), 'ext': 'mp4', 'vcodec': 'h264', 'acodec': 'aac'}],
        }
        cls.caption = cls.root / 'tweet.vtt'
        cls.caption.write_text(vtt('X closed caption')[0]['data'])

    def download(self, url, mode, manual=None, automatic=None, limited=False, stream=None):
        out = Path(tempfile.mkdtemp(dir=self.root))
        info = self.root / 'info.json'
        info.write_text(json.dumps({
            'extractor': 'youtube' if url == YOUTUBE else 'twitter',
            'title': 'Offline', 'id': 'offline1234' if url == YOUTUBE else '123456789',
            'formats': self.formats[url], 'subtitles': manual or {}, 'automatic_captions': automatic or {},
        }))
        args_for = host.args_for

        def local_args(message, work):
            args = args_for(message, work)
            self.assertNotIn('--cookies-from-browser', args)
            if '--sleep-subtitles' in args:
                args[args.index('--sleep-subtitles') + 1] = '0'
            if '--media' in args:
                args.insert(args.index('--ignore-config'), '--enable-file-urls')
                return [sys.executable, '-c', WORKER, str(host.ROOT), str(info),
                        'linked' if stream else 'limited' if limited else 'normal', *args[3:]]
            return [*args[:-2], '--enable-file-urls', '--load-info-json', str(info)]

        events = []
        job = {'cancelled': False}
        with patch.object(host, 'OUTPUT', out), patch.object(host, 'args_for', local_args), patch.object(host, 'send', events.append):
            if mode == 'text':
                host.handle({'type': 'subtitleText', 'requestId': 'text-test', 'url': stream or url,
                             'xPost': url if stream else None, 'mode': 'video', 'path': '/ignored.srt'})
                self.assertEqual(len(events), 1)
                self.assertEqual(events[0]['requestId'], 'text-test')
                self.assertNotIn('private-fixture-url', str(events))
                self.assertEqual(list(out.iterdir()), [])
                self.assertEqual(host.JOBS, {})
                return events[0]
            host.download({'url': stream or url, 'xPost': url if stream else None, 'mode': mode, 'jobId': 'local'}, job)
        self.assertIsNotNone(job['process'].poll())
        self.assertNotIn('private-fixture-url', str(events))
        result = events[-1]['patch']
        self.assertEqual(set(out.iterdir()), set(map(Path, result.get('paths', []))), result)
        return result

    def check_outputs(self, result, extensions):
        self.assertEqual(result['status'], 'complete', result)
        paths = list(map(Path, result['paths']))
        self.assertEqual([p.suffix for p in paths], extensions)
        self.assertEqual(result['bytes'], sum(p.stat().st_size for p in paths))
        for path in paths:
            self.assertGreater(path.stat().st_size, 0)
            if path.suffix in ('.srt', '.vtt'):
                continue
            tracks = json.loads(subprocess.check_output([
                'ffprobe', '-v', 'error', '-show_entries', 'stream=codec_name,duration', '-of', 'json', str(path)
            ]))['streams']
            expected = ['aac'] if path.suffix == '.m4a' else ['aac', 'h264']
            self.assertCountEqual([s['codec_name'] for s in tracks], expected)
            for track in tracks:
                self.assertAlmostEqual(float(track['duration']), 1, delta=.1)
            subprocess.run(['ffmpeg', '-v', 'error', '-xerror', '-nostdin', '-i', str(path), '-f', 'null', '-'], check=True)
        return paths

    def test_youtube_caption_requests_only_are_paced(self):
        for url in (YOUTUBE, 'https://youtu.be/offline1234', X):
            for mode in ('video', 'audio', 'subtitles', 'audio_subtitles'):
                with self.subTest(url=url, mode=mode):
                    args = host.args_for({'url': url, 'mode': mode})
                    self.assertNotIn('--cookies-from-browser', args)
                    if url != X and mode in ('subtitles', 'audio_subtitles'):
                        self.assertIn('youtube:skip=translated_subs', args)
                        self.assertGreater(float(args[args.index('--sleep-subtitles') + 1]), 0)
                    else:
                        self.assertNotIn('--sleep-subtitles', args)

    def test_plain_text_extraction_uses_only_temporary_outputs(self):
        result = self.download(YOUTUBE, 'text', automatic={'en': vtt('Hello there')})
        self.assertEqual(result['value'], {'text': 'Hello there', 'truncated': False})
        stream = 'https://video.twimg.com/amplify_video/456/vid/640x360/v.mp4'
        self.assertEqual(self.download(X, 'text', stream=stream)['value']['text'], 'Matched CC')
        self.assertIn('没有可用字幕', self.download(X, 'text')['error'])
        tracks = {'en': [{'ext': 'vtt', 'url': self.caption.as_uri()}]}
        self.assertIn('限制', self.download(YOUTUBE, 'text', tracks, limited=True)['error'])

    def test_resolved_x_asset_overrides_potentially_wrong_index(self):
        from yt_dlp import YoutubeDL
        from yt_dlp.extractor.twitter import TwitterIE
        from yt_dlp.utils import ExtractorError

        args = host.args_for({'url': X + '/video/1', 'xAsset': 'ext_tw_video/2'})
        entries = [{'id': str(i), 'formats': [{'url': f'https://video.twimg.com/ext_tw_video/{i}/clip.mp4'}]}
                   for i in (1, 2)]

        def inspect(downloader, urls):
            return downloader.get_info_extractor('Twitter')._real_extract(urls[0])

        with patch.object(YoutubeDL, 'download', inspect), patch.object(TwitterIE, '_real_extract', return_value={'entries': entries}) as resolve:
            self.assertEqual(host.media_worker(args[3:]), entries[1])
            resolve.assert_called_once_with(X)
            resolve.return_value = entries[0]
            with self.assertRaisesRegex(ExtractorError, 'LUFFY_X_ASSET_NOT_FOUND'):
                host.media_worker(args[3:])

    def test_video_and_audio_from_split_and_muxed_sources(self):
        for url in (YOUTUBE, X):
            for mode, suffix in [('video', '.mp4'), ('audio', '.m4a')]:
                with self.subTest(url=url, mode=mode):
                    self.check_outputs(self.download(url, mode, {'en': vtt('unused')}), [suffix])

    def test_youtube_manual_and_automatic_priority(self):
        manual = {'ja': vtt('Japanese'), 'en': vtt('English'), 'zh-Hans': vtt('人工字幕')}
        automatic = {'zh': vtt('自动字幕')}
        result = self.download(YOUTUBE, 'subtitles', manual, automatic)
        caption, = self.check_outputs(result, ['.srt'])
        self.assertIn('人工字幕', caption.read_text())
        automatic = {'fr': vtt('French'), 'en-orig': vtt('Auto English')}
        result = self.download(YOUTUBE, 'audio_subtitles', {'live_chat': vtt('chat')}, automatic)
        _, caption = self.check_outputs(result, ['.m4a', '.srt'])
        self.assertIn('Auto English', caption.read_text())

    def test_x_matching_post_cc_for_captured_media(self):
        stream = 'https://video.twimg.com/amplify_video/456/vid/640x360/v.mp4'
        result = self.download(X, 'audio_subtitles', stream=stream)
        _, caption = self.check_outputs(result, ['.m4a', '.srt'])
        self.assertIn('Matched CC', caption.read_text())
        unmatched = self.download(X, 'audio_subtitles', stream=stream.replace('/456/', '/123/'))
        self.check_outputs(unmatched, ['.m4a'])
        self.assertIn('没有可用字幕', unmatched['detail'])

    def test_x_external_vtt(self):
        for mode in ('subtitles', 'audio_subtitles'):
            with self.subTest(mode=mode):
                result = self.download(X, mode, {'en': [{'ext': 'vtt', 'url': self.caption.as_uri()}]})
                files = self.check_outputs(result, ['.srt'] if mode == 'subtitles' else ['.m4a', '.srt'])
                self.assertIn('X closed caption', files[-1].read_text())

    def test_x_hls_subtitle_rendition(self):
        playlist = self.root / 'captions.m3u8'
        playlist.write_text('#EXTM3U\n#EXT-X-TARGETDURATION:1\n#EXTINF:1,\ntweet.vtt\n#EXT-X-ENDLIST\n')
        track = {'ext': 'vtt', 'protocol': 'm3u8_native', 'url': playlist.as_uri()}
        result = self.download(X, 'subtitles', {'en': [track]})
        caption, = self.check_outputs(result, ['.srt'])
        self.assertIn('X closed caption', caption.read_text())

    def test_missing_captions_and_chat_only(self):
        for url, tracks in [(YOUTUBE, {'live_chat': vtt('chat')}), (X, {})]:
            with self.subTest(url=url):
                result = self.download(url, 'subtitles', tracks)
                self.assertEqual(result['status'], 'error')
                self.assertIn('字幕', result['error'])
                result = self.download(url, 'audio_subtitles', tracks)
                self.check_outputs(result, ['.m4a'])
                self.assertIn('字幕', result['detail'])

    def test_blank_cues_are_not_saved(self):
        for data in ('', '1\n00:00:00,000 --> 00:00:00,800\n  \n'):
            with self.subTest(data=data):
                result = self.download(X, 'audio_subtitles', {'en': [{'ext': 'srt', 'data': data}]})
                self.check_outputs(result, ['.m4a'])
                self.assertIn('字幕', result['detail'])

    def test_youtube_rate_limit_does_not_remove_audio(self):
        tracks = {'en': [{'ext': 'vtt', 'url': self.caption.as_uri()}]}
        result = self.download(YOUTUBE, 'subtitles', tracks, limited=True)
        self.assertEqual(result['status'], 'error')
        self.assertRegex(result['error'], '限制|429')
        result = self.download(YOUTUBE, 'audio_subtitles', tracks, limited=True)
        self.check_outputs(result, ['.m4a'])
        self.assertRegex(result['detail'], '限制|429')


class CaptionSelectionTests(unittest.TestCase):
    def test_recent_asset_only_on_x_posts(self):
        for mode in host.MODES:
            args = host.args_for({'url': X + '/video/2?s=20', 'xAsset': 'amplify_video/9', 'mode': mode})
            self.assertEqual(args[3:5], ['--x-asset', 'amplify_video/9'])
            self.assertEqual(args[-1], X + '/video/2')
        for url, asset in ((X, '--option'), (X, 'ext_tw_video/2?private'), (YOUTUBE, 'ext_tw_video/2')):
            with self.assertRaises(ValueError):
                host.args_for({'url': url, 'xAsset': asset})

    def test_plain_text_is_bounded_and_ignores_headers_tags_and_rolling_repeats(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / 'test.vtt'
            cue = '\n\n00:00.000 --> 00:01.000 align:start\n'
            path.write_text('WEBVTT' + cue + '<b>Hello &amp; hi</b>\n字幕' + cue + '字幕\n下一行')
            self.assertEqual(host.plain_captions(path), {'text': 'Hello & hi\n字幕\n下一行', 'truncated': False})
            path.write_text('WEBVTT' + cue + '😀' * (host.TEXT_LIMIT + 1))
            result = host.plain_captions(path)
            self.assertTrue(result['truncated'])
            self.assertEqual(len(result['text']), host.TEXT_LIMIT)
            self.assertLess(len(json.dumps(result)), 1024 * 1024)
            path.unlink()
            path.symlink_to(Path(work) / 'outside.txt')
            path.write_text('WEBVTT' + cue + 'private')
            self.assertIsNone(host.caption_file(Path(work), text_only=True))

    def test_x_scoped_metadata(self):
        stream = 'https://video.twimg.com/ext_tw_video/123/pl/a.m3u8'
        msg = {'url': stream, 'mode': 'subtitles'}
        for url in ('https://x.com.evil.test/u/status/1', 'https://example.com/', 'https://x.com/u/status/1/other'):
            self.assertNotIn('--x-post', host.args_for({**msg, 'xPost': url}))
        args = host.args_for({**msg, 'xPost': X + '?s=10'})
        self.assertEqual(args[args.index('--x-post') + 1], X)
        self.assertNotIn('--x-post', host.args_for({**msg, 'mode': 'audio', 'xPost': X}))
        self.assertNotIn('--x-post', host.args_for({**msg, 'url': YOUTUBE, 'xPost': X}))

    def test_x_variant_types(self):
        self.assertIsNone(host.x_variant_subtitles({'url': 'https://video.twimg.com/clip.mp4'}))
        self.assertEqual(host.x_variant_subtitles({'url': 'https://video.twimg.com.example/clip.vtt'}), {})
        url = 'https://video.twimg.com/clip.srt?track=1'
        self.assertEqual(host.x_variant_subtitles({'url': url}), {'und': [{'ext':'srt', 'url':url}]})

    def test_rate_limit_and_login_never_expose_url_or_suggest_cookie_read_failure(self):
        for marker, expected in [('Sign in to confirm you are not a bot', '登录或验证'),
                                 ('HTTP Error 429: Too Many Requests', '限制')]:
            result = host.download_error(marker + ' --cookies-from-browser private-fixture-url', '失败')
            self.assertIn(expected, result)
            self.assertNotIn('private-fixture-url', result)

    def test_skip_translation_and_chat_in_favor_of_original_asr(self):
        automatic = {'zh': [{'ext':'vtt', 'url':'https://example.org/get?lang=en&tlang=zh'}],
                     'en-orig': vtt('original')}
        selected = host.preferred_subtitles({'live_chat': vtt('chat')}, automatic)
        self.assertEqual(selected, {'en-orig': automatic['en-orig']})

    def test_reject_blank_tags_and_inverted_cues(self):
        with tempfile.TemporaryDirectory() as work:
            path = Path(work) / 'test.vtt'
            for body in ('00:01.000 --> 00:00.000\nwords', '00:00.000 --> 00:01.000\n<i>&nbsp;</i>'):
                path.write_text('WEBVTT\n\n' + body)
                self.assertIsNone(host.caption_file(Path(work)))
            path.write_text('WEBVTT\n\n00:00.000 --> 00:01.000 align:start\nHello')
            self.assertEqual(host.caption_file(Path(work)), path)
