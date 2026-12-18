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

    def test_real_sdk_schema_has_optional_directory_without_changing_required_inputs(self):
        tool = next(t for t in asyncio.run(self.server.mcp.list_tools()) if t.name == 'download_video')
        self.assertEqual(tool.inputSchema['required'], ['connection', 'tab_id', 'page_url'])
        self.assertEqual(tool.inputSchema['properties']['output_directory']['default'], None)
        self.assertEqual(tool.inputSchema['properties']['output_directory']['anyOf'], [{'type': 'string'}, {'type': 'null'}])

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
