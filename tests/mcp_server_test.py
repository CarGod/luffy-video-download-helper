import asyncio
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import Mock, patch

NATIVE = Path(__file__).resolve().parents[1] / 'native'
sys.path.insert(0, str(NATIVE))
import bridge


@unittest.skipUnless(importlib.util.find_spec('mcp'), 'MCP SDK required (use the native helper Python environment)')
class MCPServerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(prefix='luffy-mcp-test-')
        self.root = Path(self.tmp.name).resolve()
        self.request = Mock(return_value={'jobId': 'test-job', 'transport': 'browser'})
        with patch.object(bridge, 'runtime_dir', return_value=self.root / 'run'), patch.object(bridge, 'request', self.request):
            spec = importlib.util.spec_from_file_location('tested_mcp_server', NATIVE / 'mcp_server.py')
            self.server = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(self.server)
        self.start = patch.object(self.server.outputs, 'start')
        self.start.start()

    def tearDown(self):
        self.start.stop()
        self.server.outputs.close()
        self.tmp.cleanup()

    def download(self, **kwargs):
        return self.server.download_video('123', 7, 'https://example.com/video', **kwargs)

    def test_default_and_null_leave_request_result_and_directory_unchanged(self):
        result = self.download()
        self.assertIs(result, self.request.return_value)
        self.assertNotIn('output_directory', result)
        self.assertNotIn('outputDirectory', self.request.call_args.args[1])
        self.assertEqual(self.request.call_args.args[1], {'action': 'download', 'tabId': 7,
            'pageUrl': 'https://example.com/video', 'mediaId': None, 'quality': 'best',
            'format': 'mp4', 'cookies': 'none', 'variantIndex': None, 'audioIndex': None})
        self.download(output_directory=None)
        self.assertFalse((self.root / 'run').exists())

    def test_custom_directory_is_local_and_registered_after_submission(self):
        directory = self.root / '完整路径' / '素材库'
        result = self.download(output_directory=str(directory))
        self.assertEqual(result['output_directory'], str(directory))
        self.assertTrue(directory.is_dir())
        self.assertEqual(result['jobId'], 'test-job')
        self.assertNotIn('outputDirectory', self.request.call_args.args[1])
        self.assertTrue(self.server.outputs._record_path('123', 'test-job').is_file())

    def test_invalid_directory_stops_before_download(self):
        for directory in ['', 'relative/directory', '/tmp/\x00bad']:
            with self.subTest(directory=directory), self.assertRaises(ValueError):
                self.download(output_directory=directory)
        self.request.assert_not_called()

    def test_registration_failure_returns_started_job_id_and_explicit_error(self):
        with patch.object(self.server.outputs, 'register', side_effect=OSError('state disk full')):
            result = self.download(output_directory=str(self.root / 'valid'))
        self.assertEqual(result['jobId'], 'test-job')
        self.assertIn('勿重复下载', result['output_directory_error'])
        self.assertIn('state disk full', result['output_directory_error'])
        self.assertEqual(self.request.call_count, 1)

    def test_real_sdk_schema_allows_recent_id_and_optional_directory(self):
        tools = {t.name: t for t in asyncio.run(self.server.mcp.list_tools())}
        tool = tools['download_video']
        for name in ('list_recent_videos', 'clear_recent_videos', 'get_subtitle_text', 'download_video'):
            self.assertEqual(tools[name].inputSchema['required'], ['connection'])
        self.assertEqual(tools['list_recent_videos'].inputSchema['properties']['limit']['maximum'], 20)
        self.assertEqual(tool.inputSchema['properties']['recent_id']['default'], None)
        self.assertEqual(tool.inputSchema['properties']['output_directory']['default'], None)
        self.assertEqual(tool.inputSchema['properties']['output_directory']['anyOf'], [{'type': 'string'}, {'type': 'null'}])

    def test_recent_filters_times_and_explicit_clear(self):
        self.server.list_recent_videos('123', 'youtube', '2026-01-01T08:00:00+08:00', 1767225600001, 2)
        self.request.assert_called_with('123', {'action': 'recent', 'site': 'youtube',
                                               'since': 1767225600000, 'until': 1767225600001, 'limit': 2})
        self.server.clear_recent_videos('123', site='x', before='2026-01-01T00:00:00Z')
        self.request.assert_called_with('123', {'action': 'clearRecent', 'site': 'x',
                                               'before': 1767225600000, 'all': False})
        self.server.clear_recent_videos('123', all=True)
        self.request.assert_called_with('123', {'action': 'clearRecent', 'site': None, 'before': None, 'all': True})

    def test_invalid_filters_and_accidental_clear_are_rejected_locally(self):
        for args in ({'limit': 0}, {'limit': 21}, {'since': 2, 'until': 1}, {'until': 'yesterday'}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.server.list_recent_videos('123', **args)
        for args in ({}, {'all': False}, {'before': '2026-01-01'}, {'site': 'x', 'all': True}, {'all': True, 'before': 1}):
            with self.subTest(args=args), self.assertRaises(ValueError):
                self.server.clear_recent_videos('123', **args)
        self.request.assert_not_called()

    def test_recent_download_no_page_lookup_and_local_output_registration(self):
        directory = self.root / 'recent'
        result = self.server.download_video('123', recent_id='yt:offline1234', output_directory=str(directory))
        self.request.assert_called_once_with('123', {'action': 'downloadRecent', 'recentId': 'yt:offline1234',
                                                    'quality': 'best', 'format': 'mp4', 'cookies': 'none'})
        self.assertEqual(result['output_directory'], str(directory))
        self.request.reset_mock()
        self.request.return_value = {'jobId': 'caption-job'}
        self.server.download_video('123', recent_id='yt:offline1234', mode='subtitles')
        self.assertEqual(self.request.call_count, 1)
        self.assertEqual(self.request.call_args.args[1]['action'], 'downloadRecent')
        self.assertEqual(self.request.call_args.args[1]['mode'], 'subtitles')

    def test_text_all_sources(self):
        self.request.return_value = {'text': '字幕', 'truncated': False}
        for source, payload in [
                ({'recent_id': 'yt:offline1234'}, {'recentId': 'yt:offline1234'}),
                ({'url': 'https://youtu.be/offline1234'}, {'url': 'https://youtu.be/offline1234'}),
                ({'tab_id': 7, 'page_url': 'https://example.org', 'media_id': 'abc'},
                 {'tabId': 7, 'pageUrl': 'https://example.org', 'mediaId': 'abc'})]:
            actual = self.server.get_subtitle_text('123', **source)
            self.assertEqual(actual, self.request.return_value)
            self.request.assert_called_with('123', {'action': 'subtitleText', **payload, 'cookies': 'none'})

    def test_reject_mixed_and_missing_sources(self):
        for operation in (self.server.get_subtitle_text, self.server.download_video):
            for args in ({}, {'recent_id': ''}, {'tab_id': 1}, {'recent_id': 'x:1:1', 'media_id': 'abc'},
                         {'recent_id': 'x:1:1', 'tab_id': 1, 'page_url': 'https://example.org'}):
                with self.subTest(args=args), self.assertRaises(ValueError):
                    operation('123', **args)
        with self.assertRaises(ValueError):
            self.server.get_subtitle_text('123', recent_id='x:1:1', url='https://example.org')
        with self.assertRaises(ValueError):
            self.server.download_video('123', recent_id='x:1:1', variant_index=0)
        self.request.assert_not_called()

    def test_get_jobs_defaults_are_identical(self):
        result = {'jobs': [{'id': 'old-job', 'status': 'complete', 'path': '/old/default/video.mp4'}]}
        self.request.return_value = result
        self.assertEqual(self.server.get_jobs('123'), result)
        self.request.assert_called_once_with('123', {'action': 'jobs', 'jobId': None})

    def test_failed_submission_is_not_retried_or_registered(self):
        self.request.side_effect = ValueError('浏览器响应超时；下载可能已开始，请先查询任务，勿自动重试')
        with self.assertRaisesRegex(ValueError, '勿自动重试'):
            self.download(output_directory=str(self.root / 'valid'))
        self.assertEqual(self.request.call_count, 1)
        self.assertFalse(self.server.outputs.state_directory.exists())

    def test_modes_in_schema_and_bridge(self):
        modes = ['video', 'audio', 'subtitles', 'audio_subtitles']
        tool = next(t for t in asyncio.run(self.server.mcp.list_tools()) if t.name == 'download_video')
        self.assertEqual(tool.inputSchema['properties']['mode']['default'], 'video')
        self.assertEqual(tool.inputSchema['properties']['mode']['enum'], modes)
        self.download(mode='video')
        self.assertNotIn('mode', self.request.call_args.args[1])
        for mode in modes[1:]:
            with self.subTest(mode=mode):
                self.request.side_effect = [{'modes': modes}, {'jobId': 'test-job'}]
                result = self.download(mode=mode)
                self.assertEqual(result['jobId'], 'test-job')
                self.assertEqual(self.request.call_args.args[1]['mode'], mode)
                self.assertEqual(self.request.call_args.args[1]['cookies'], 'none')

    def test_invalid_mode_or_old_extension_cannot_start_a_video(self):
        with self.assertRaisesRegex(ValueError, '下载模式'):
            self.download(mode='invalid')
        self.request.assert_not_called()
        with self.assertRaisesRegex(ValueError, '重新加载'):
            self.download(mode='audio')
        self.request.assert_called_once_with('123', {'action': 'connection'})

    def multi_job(self):
        directory = self.root / '素材'
        paths = [self.root / 'sound.m4a', self.root / 'sound.zh.srt']
        for item in paths:
            item.write_bytes(item.suffix.encode())
        job = {'id': 'test-job', 'paths': list(map(str, paths)), 'path': str(paths[0]),
               'status': 'complete', 'mode': 'audio_subtitles', 'detail': '已完成'}
        self.request.side_effect = [{'modes': ['audio_subtitles']}, {'jobId': job['id']}]
        self.download(mode=job['mode'], output_directory=str(directory))
        self.request.side_effect = None
        self.request.return_value = {'jobs': [job]}
        return directory, paths

    def test_get_jobs_moves_all_outputs_and_preserves_conflicts(self):
        directory, paths = self.multi_job()
        (directory / paths[0].name).write_bytes(b'existing')
        saved = self.server.get_jobs('123')['jobs'][0]
        self.assertEqual(saved['status'], 'complete')
        self.assertEqual(saved['filename'], 'sound (1).m4a')
        self.assertEqual(saved['path'], saved['paths'][0])
        self.assertEqual(saved['bytes'], 8)
        self.assertEqual((directory / paths[0].name).read_bytes(), b'existing')
        self.assertEqual([Path(p).read_bytes() for p in saved['paths']], [b'.m4a', b'.srt'])
        self.assertTrue(all(Path(p).parent == directory for p in saved['paths']))
        self.assertFalse(any(p.exists() for p in paths))
        self.assertEqual(self.server.get_jobs('123')['jobs'][0], saved)

    def test_subtitle_move_failure_reports_saved_audio_and_remaining_source(self):
        directory, paths = self.multi_job()
        paths[1].write_bytes(b'')
        saved = self.server.get_jobs('123')['jobs'][0]
        self.assertEqual(saved['status'], 'error')
        self.assertEqual(saved['paths'], [str(directory / paths[0].name)])
        self.assertEqual(saved['source_path'], str(paths[1]))
        self.assertTrue(paths[1].exists())
        self.assertEqual(self.server.get_jobs('123')['jobs'][0], saved)

    def test_restart_between_outputs_does_not_repeat_first_move(self):
        directory, paths = self.multi_job()
        original = self.server.outputs._move

        def interrupted(record, path, source):
            original(record, path, source)
            raise KeyboardInterrupt

        with patch.object(self.server.outputs, '_move', interrupted), self.assertRaises(KeyboardInterrupt):
            self.server.get_jobs('123')
        self.assertFalse(paths[0].exists())
        self.assertTrue(paths[1].exists())
        saved = self.server.get_jobs('123')['jobs'][0]
        self.assertEqual(saved['status'], 'complete')
        self.assertEqual(saved['paths'], [str(directory / p.name) for p in paths])
