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
URL = 'https://www.bilibili.com/video/BV1ZZmdzoEho/'


class ModeTests(unittest.TestCase):
    def test_part_and_headers(self):
        args = host.args_for({'url': URL.replace('www.', 'm.') + '?p=2&tracking=x#fragment'})
        self.assertEqual(args[-1], URL + '?p=2')
        self.assertNotIn('--cookies-from-browser', args)
        self.assertIn('bv*+ba/b', args)
        self.assertEqual(host.bilibili_page('https://bilibili.com/video/av12?p=3'), 'https://www.bilibili.com/video/av12/?p=3')
        self.assertIsNone(host.bilibili_page('https://fakebilibili.com/video/av12'))
        self.assertEqual(host.args_for({'url': URL, 'mode': 'video'}), host.args_for({'url': URL}))
        self.assertNotIn('--restrict-filenames', args)
        self.assertIn('--windows-filenames', args)

    def test_prefer_signed_site_mirrors_only_within_same_track(self):
        original = 'https://peer.example/track.m4s'
        sound = 'https://audio.bilivideo.com/a.m4s?sig=sample'
        picture = 'https://video.bilivideo.com/v.m4s'
        audio = {'base_url': original, 'backup_url': [
            'https://fake.bilivideo.com.example/a', 'http://cdn.bilivideo.com/a', sound]}
        video = {'baseUrl': picture, 'backupUrl': [original]}
        untouched = {'baseUrl': original}
        host.prefer_bilibili_cdn({'dash': {'audio': [audio], 'video': [video, untouched]}})
        self.assertEqual(audio['baseUrl'], sound)
        self.assertEqual(video['baseUrl'], picture)
        self.assertEqual(untouched['baseUrl'], original)

    def test_mode_options(self):
        for mode in ['audio', 'subtitles', 'audio_subtitles']:
            args = host.args_for({'mode': mode, 'url': URL, 'cookies': 'chrome'})
            self.assertEqual(args[args.index('--cookies-from-browser') + 1], 'chrome')
            self.assertEqual('--skip-download' in args, mode == 'subtitles')
            self.assertEqual('--write-subs' in args, mode != 'audio')
            self.assertEqual('--write-auto-subs' in args, mode != 'audio')
            self.assertEqual('--extract-audio' in args, mode != 'subtitles')
            self.assertEqual('m4a' in args, mode != 'subtitles')
        for mode in ['', None, 'audio; echo', ['video']]:
            with self.assertRaises(ValueError):
                host.args_for({'mode': mode, 'url': URL})

    def test_preferred_caption(self):
        track = [{'ext': 'srt'}]
        self.assertEqual(host.preferred_subtitles({'danmaku': track, 'live_chat': track}, None), {})
        for manual, automatic, expected in [
                (['en', 'ai-zh', 'zh-CN'], ['zh-Hans'], 'zh-CN'),
                (['danmaku', 'ai-zh'], [], 'ai-zh'),
                ([], ['en', 'en-orig'], 'en-orig'),
                (['ja'], [], 'ja')]:
            result = host.preferred_subtitles(dict.fromkeys(manual, track), dict.fromkeys(automatic, track))
            self.assertEqual(result, {expected: track})

    def test_private_errors_and_missing_tracks(self):
        self.assertNotIn('sensitive', host.download_error('Cookie: sensitive', '失败'))
        for streams in [
            [{'codec_type': 'video'}],
            [{'codec_type': 'video', 'duration': '10'}, {'codec_type': 'audio', 'duration': '5'}],
        ]:
            with patch.object(subprocess, 'check_output', return_value=json.dumps({'streams': streams})):
                with self.assertRaisesRegex(ValueError, '音轨'):
                    host.check_tracks(Path('test.mp4'), False)


@unittest.skipUnless(importlib.util.find_spec('yt_dlp'), 'Requires the native helper virtual environment')
class OfflineDownloadTests(unittest.TestCase):
    """Run the actual yt-dlp/FFmpeg pipeline against a local DASH-shaped fixture."""

    @classmethod
    def setUpClass(cls):
        from yt_dlp.version import __version__
        if __version__ < '2025.11':
            raise unittest.SkipTest('Use the native helper venv with yt-dlp JS runtime support')
        directory = tempfile.TemporaryDirectory()
        cls.addClassCleanup(directory.cleanup)
        cls.root = Path(directory.name)
        cls.video, cls.audio = cls.root / 'video.mp4', cls.root / 'audio.m4a'
        subprocess.run(['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=160x90:rate=12:duration=1',
                        '-f', 'lavfi', '-i', 'sine=frequency=500:duration=1',
                        '-map', '0:v', '-c:v', 'libx264', str(cls.video),
                        '-map', '1:a', '-c:a', 'aac', str(cls.audio)], check=True)

    def download(self, mode, captions=True, title='test', folder=None):
        out = self.root / (folder or (mode + str(captions)))
        info = self.root / 'info.json'
        tracks = {'danmaku': [{'ext': 'xml', 'data': '<xml/>'}]}
        if captions is True:
            tracks['ai-zh'] = [{'ext': 'srt', 'data': '1\n00:00:00,000 --> 00:00:00,800\n字幕测试\n'}]
        automatic = {}
        if captions == 'auto':
            automatic['en-orig'] = [{'ext': 'vtt', 'data': 'WEBVTT\n\n00:00:00.000 --> 00:00:00.800\nAuto caption\n'}]
        info.write_text(json.dumps({
            'automatic_captions': automatic,
            'title': title, 'id': 'BV1ZZmdzoEho', 'extractor': 'BiliBili', 'subtitles': tracks,
            'formats': [
                {'format_id': 'audio', 'url': self.audio.as_uri(), 'ext': 'm4a', 'acodec': 'aac', 'vcodec': 'none'},
                {'format_id': 'video', 'url': self.video.as_uri(), 'ext': 'mp4', 'vcodec': 'h264', 'acodec': 'none'}]
        }))
        original = host.args_for

        def offline_args(message, work):
            args = original(message, work)
            # File URLs and injected metadata are test-only. No HTTP service or
            # live credentials are needed for these end-to-end job assertions.
            flags = ['--enable-file-urls', *args[3:-2]]
            if '--media' in args:
                script = ('import sys, yt_dlp; sys.path.insert(0, sys.argv[1]); import host; '
                          'yt_dlp.YoutubeDL.download=lambda self,urls:self.download_with_info_file(sys.argv[2]); '
                          'sys.exit(host.media_worker(sys.argv[3:]))')
                return [sys.executable, '-c', script, str(host.ROOT), str(info), *flags]
            return [*args[:3], *flags, '--load-info-json', str(info)]

        events = []
        with patch.object(host, 'OUTPUT', out), patch.object(host, 'args_for', offline_args), patch.object(host, 'send', events.append):
            host.download({'mode': mode, 'url': URL, 'jobId': 'test'}, {'cancelled': False})
        self.assertFalse(list(out.glob('.luffy-*')))
        self.patches = [event['patch'] for event in events]
        return events[-1]['patch']

    def test_progress_leaves_the_parsing_state(self):
        # --print makes yt-dlp quiet. Without explicit progress output the popup
        # shows "解析网站视频" for the whole download and looks stuck.
        for mode, stages in [('video', ['preparing', 'downloading', 'merging']),
                             ('audio', ['preparing', 'downloading', 'converting'])]:
            with self.subTest(mode=mode):
                result = self.download(mode)
                self.assertEqual(result['status'], 'complete', result)
                statuses = [p['status'] for p in self.patches if 'status' in p]
                self.assertTrue(set(stages) <= set(statuses), statuses)
                positions = [statuses.index(stage) for stage in stages]
                self.assertEqual(positions, sorted(positions), statuses)
                downloading = [p for p in self.patches if p.get('status') == 'downloading']
                self.assertGreater(max(p['bytes'] for p in downloading), 0)
                self.assertGreater(max(p['progress'] for p in downloading), 0)

    def test_unicode_filenames_and_sanitization(self):
        cases = [
            ('zh', '知乎十周年全新品牌片发布：《有问题，就会有答案》',
             '知乎十周年全新品牌片发布：《有问题，就会有答案》 [BV1ZZmdzoEho].mp4'),
            ('cjk', '日本語タイトル・한국어 제목：《テスト？》：答え！',
             '日本語タイトル・한국어 제목：《テスト？》：答え！ [BV1ZZmdzoEho].mp4'),
            ('illegal', '标题/包含\\非法:字符*问号?引号"尖括号<>竖线|\n\t结束', None),
            ('long', '超长中文标题测试' * 25, None),
        ]
        for key, title, expected_name in cases:
            with self.subTest(case=key):
                result = self.download('video', captions=False, title=title, folder='unicode-' + key)
                self.assertEqual(result['status'], 'complete', result)
                name = result['filename']
                self.assertEqual(Path(result['path']).name, name)
                self.assertEqual(Path(result['path']).resolve().parent, (self.root / ('unicode-' + key)).resolve())
                if expected_name:
                    self.assertEqual(name, expected_name)
                elif key == 'illegal':
                    self.assertIn('标题', name)
                    self.assertIn('结束', name)
                    for ch in '/\\:*?"<>|\n\r\t\x00':
                        self.assertNotIn(ch, name)
                    self.assertTrue(name.endswith(' [BV1ZZmdzoEho].mp4'), name)
                else:
                    self.assertTrue(name.startswith('超长中文标题测试'), name)
                    self.assertTrue(name.endswith(' [BV1ZZmdzoEho].mp4'), name)
                    self.assertLessEqual(len(name.encode('utf-8')), 200)

    def test_real_files(self):
        for mode, expected in [('video', ['.mp4']), ('audio', ['.m4a']), ('subtitles', ['.srt']),
                               ('audio_subtitles', ['.m4a', '.srt'])]:
            with self.subTest(mode=mode):
                result = self.download(mode)
                self.assertEqual(result['status'], 'complete', result)
                files = list(map(Path, result['paths']))
                self.assertEqual(result['path'], str(files[0]))
                self.assertEqual(result['filename'], files[0].name)
                self.assertEqual([f.suffix for f in files], expected)
                self.assertEqual(result['bytes'], sum(f.stat().st_size for f in files))
                if '.srt' in expected:
                    self.assertIn('字幕测试', files[-1].read_text())
                if mode != 'subtitles':
                    host.check_tracks(files[0], mode != 'video')

    def test_auto_vtt_to_srt(self):
        result = self.download('subtitles', 'auto')
        self.assertEqual(result['status'], 'complete', result)
        subtitle = Path(result['path'])
        self.assertEqual(subtitle.suffix, '.srt')
        self.assertIn('Auto caption', subtitle.read_text())

    def test_no_real_captions(self):
        result = self.download('subtitles', False)
        self.assertEqual(result['status'], 'error')
        self.assertIn('没有可用字幕', result['error'])
        result = self.download('audio_subtitles', False)
        self.assertEqual(result['status'], 'complete', result)
        self.assertIn('没有可用字幕', result['detail'])
        self.assertEqual(len(result['paths']), 1)
        self.assertTrue(Path(result['path']).is_file())
