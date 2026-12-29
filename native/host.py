#!/usr/bin/env python3
"""Luffy native messaging host. No listening network port, no shell command input."""
import html, json, os, re, signal, struct, subprocess, sys, threading, uuid, shutil, tempfile
from pathlib import Path
from urllib.parse import parse_qs, urlparse

ROOT = Path(__file__).resolve().parent
OUTPUT = Path.home() / 'Downloads' / 'Luffy'
WRITE_LOCK = threading.Lock()
JOBS = {}
JOB_LOCK = threading.Lock()
MODES = ('video', 'audio', 'subtitles', 'audio_subtitles')
NO_SUBTITLES = '当前没有可用字幕。部分视频需在下载选项中选择已登录的浏览器后重试'


def bilibili_page(url):
    """Use the desktop extractor, preserving the selected anthology part."""
    u = urlparse(url)
    if u.hostname not in ('bilibili.com', 'www.bilibili.com', 'm.bilibili.com') or u.port:
        return None
    match = re.fullmatch(r'/video/(BV[a-zA-Z0-9]{10}|av[1-9][0-9]*)/?', u.path)
    if not match:
        return None
    part = parse_qs(u.query).get('p', [''])[-1]
    suffix = '?p=' + part if re.fullmatch(r'[1-9][0-9]{0,7}', part) else ''
    return f'https://www.bilibili.com/video/{match[1]}/{suffix}'


def preferred_subtitles(manual, automatic):
    """Pick one real caption, never Bilibili comments or a YouTube chat replay."""
    choices = []
    for auto, tracks in enumerate((manual or {}, automatic or {})):
        for lang, formats in tracks.items():
            if not formats or not re.fullmatch(r'[a-zA-Z0-9_-]{1,48}', lang):
                continue
            code = lang.lower().replace('_', '-').removeprefix('ai-')
            if code.startswith(('danmaku', 'live-chat', 'comments', 'chat-replay')):
                continue
            # A YouTube auto-translation (tlang) is not the source ASR
            # track. Request only one original caption, avoiding translation
            # endpoints and the corresponding extra requests.
            formats = [f for f in formats if f.get('ext') != 'json' and
                       not re.search(r'[?&]tlang=', f.get('url') or '')]
            if not formats:
                continue
            language = code.split('-')[0]
            rank = 0 if language in ('zh', 'cmn', 'yue') else 1 if language == 'en' else 2
            priority = (rank, auto or lang.startswith('ai-'), not code.endswith('-orig'))
            choices.append((priority, {lang: formats}))
    return min(choices, key=lambda entry: entry[0])[1] if choices else {}


def prefer_bilibili_cdn(play_info):
    """Prefer the site's signed HTTPS CDN mirrors over peer-cache addresses."""
    dash = (play_info or {}).get('dash') or {}
    for kind in ('audio', 'video'):
        for track in dash.get(kind) or []:
            urls = [track.get('baseUrl') or track.get('base_url'),
                    *(track.get('backupUrl') or track.get('backup_url') or [])]
            for url in urls:
                if not isinstance(url, str):
                    continue
                parsed = urlparse(url)
                if (parsed.scheme == 'https' and not parsed.username and not parsed.password
                        and (parsed.hostname or '').endswith('.bilivideo.com') and not parsed.port):
                    track['baseUrl'] = url
                    break


def x_post_url(value):
    if not isinstance(value, str):
        return None
    u = urlparse(value)
    if (u.scheme == 'https' and u.netloc in ('x.com', 'www.x.com', 'twitter.com', 'www.twitter.com')
            and re.fullmatch(r'/[\w]+/status/\d+(?:/video/\d+)?/?', u.path, re.ASCII)):
        return 'https://' + u.netloc + u.path


def x_asset(url):
    u = urlparse(url)
    if u.scheme == 'https' and u.netloc == 'video.twimg.com':
        match = re.match(r'^/((?:ext_tw_video|amplify_video|tweet_video)/[0-9]+)/', u.path)
        return match[1] if match else None


def x_variant_subtitles(variant):
    """Explicit caption variants must never be treated as MP4 renditions."""
    url = variant.get('url') or ''
    parsed = urlparse(url)
    mime = (variant.get('content_type') or '').partition(';')[0].lower()
    ext = {'text/vtt': 'vtt', 'application/x-subrip': 'srt'}.get(mime)
    ext = ext or parsed.path.rsplit('.', 1)[-1].lower()
    if ext not in ('vtt', 'srt'):
        return None
    if parsed.scheme != 'https' or parsed.netloc not in ('video.twimg.com', 'pbs.twimg.com'):
        return {}
    language = variant.get('language') or variant.get('lang') or 'und'
    return {language: [{'url': url, 'ext': ext}]}


def x_post_entry(post, asset):
    # Inspect only the actual video entries. Never follow an unrelated URL
    # from the tweet text or attach a different clip's subtitles.
    for entry in post.get('entries') or [post]:
        for fmt in entry.get('formats') or []:
            if asset and any(x_asset(fmt.get(key) or '') == asset for key in ('url', 'manifest_url')):
                return entry
    return None


def x_post_captions(post, asset):
    return (x_post_entry(post, asset) or {}).get('subtitles') or {}


def media_worker(argv):
    # Keep extraction, cookies, subtitle selection and downloading in one
    # cancellable child. A second metadata fetch can expire signed media URLs.
    from yt_dlp import YoutubeDL, parse_options
    from yt_dlp.utils import DownloadError, ExtractorError

    post = None
    requested_asset = None
    if argv[:1] == ['--x-post']:
        post = x_post_url(argv[1])
        argv = argv[2:]
    elif argv[:1] == ['--x-asset']:
        requested_asset = argv[1]
        argv = argv[2:]

    class MediaDownloader(YoutubeDL):
        def report_warning(self, message, *args, **kwargs):
            # --ignore-errors downgrades failed caption requests to warnings.
            # Forward only a fixed signal, never headers or the signed URL.
            if self.params.get('writesubtitles'):
                signal = site_restriction(message)
                if signal:
                    print('LUFFY_CAPTIONS:' + signal, flush=True)
            return super().report_warning(message, *args, **kwargs)

        def process_video_result(self, info_dict, download=True):
            # Native HLS extraction normally finds EXT-X-MEDIA subtitles.
            # A captured MP4 or master can also have separate post-level CC.
            if post and asset and not preferred_subtitles(info_dict.get('subtitles'), info_dict.get('automatic_captions')):
                try:
                    metadata = self.get_info_extractor('Twitter').extract(post)
                    info_dict['subtitles'] = x_post_captions(metadata, asset)
                except (ExtractorError, DownloadError) as exc:
                    print('LUFFY_CAPTIONS:' + (site_restriction(str(exc)) or 'lookup_failed'), flush=True)
            return super().process_video_result(info_dict, download)

        def process_subtitles(self, video_id, normal_subtitles, automatic_captions):
            if not self.params.get('writesubtitles'):
                return super().process_subtitles(video_id, normal_subtitles, automatic_captions)
            selected = preferred_subtitles(normal_subtitles, automatic_captions)
            if selected:
                print('LUFFY_CAPTIONS:available', flush=True)
            return super().process_subtitles(video_id, selected, {})

    options = parse_options(argv)
    asset = x_asset(options.urls[0]) if post and len(options.urls) == 1 else None
    with MediaDownloader(options.ydl_opts) as downloader:
        if asset or any(x_post_url(url) for url in options.urls):
            from yt_dlp.extractor.twitter import TwitterIE as TwitterExtractor

            class TwitterIE(TwitterExtractor):
                def _real_extract(self, url):
                    if not requested_asset:
                        return super()._real_extract(url)
                    # An index can count photos or point into a quoted post.
                    # Resolve fresh formats once and accept only the watched clip.
                    metadata = super()._real_extract(re.sub(r'/video/\d+/?$', '', url))
                    entry = x_post_entry(metadata, requested_asset)
                    if not entry:
                        raise ExtractorError('LUFFY_X_ASSET_NOT_FOUND', expected=True)
                    return entry

                def _extract_variant_formats(self, variant, video_id):
                    tracks = x_variant_subtitles(variant)
                    if tracks is not None:
                        return [], tracks
                    return super()._extract_variant_formats(variant, video_id)

            downloader.add_info_extractor(TwitterIE())
        if any(bilibili_page(url) for url in options.urls):
            from yt_dlp.extractor.bilibili import BiliBiliIE as BiliExtractor

            # Same extractor key, scoped to this job. yt-dlp still handles
            # WBI, access checks, cookies, Referer and matching audio tracks.
            class BiliBiliIE(BiliExtractor):
                def extract_formats(self, play_info):
                    prefer_bilibili_cdn(play_info)
                    return super().extract_formats(play_info)

            downloader.add_info_extractor(BiliBiliIE())
        try:
            return downloader.download(options.urls)
        except DownloadError as exc:
            # With --skip-download yt-dlp can raise before report_warning.
            restriction = site_restriction(str(exc))
            if restriction:
                print('LUFFY_CAPTIONS:' + restriction, flush=True)
            return 1


def send(message):
    data = json.dumps(message, ensure_ascii=False).encode('utf-8')
    with WRITE_LOCK:
        sys.stdout.buffer.write(struct.pack('<I', len(data)) + data)
        sys.stdout.buffer.flush()


def validate_url(value):
    if not isinstance(value, str) or len(value) > 16384:
        raise ValueError('无效的视频链接')
    u = urlparse(value)
    if u.scheme not in ('https', 'http') or not u.hostname or u.username or u.password:
        raise ValueError('仅支持 HTTP/HTTPS 视频链接')
    # The helper also accepts generic HLS, but cannot access local/private networks.
    import ipaddress
    host = u.hostname.lower()
    if host in ('localhost',) or host.endswith(('.local', '.localhost')):
        raise ValueError('本机助手不接受本地网络地址')
    try:
        if not ipaddress.ip_address(host).is_global:
            raise ValueError('本机助手不接受私有网络地址')
    except ValueError as e:
        if '私有' in str(e):
            raise
    return value


def args_for(message, output=OUTPUT):
    url = validate_url(message.get('url'))
    url = bilibili_page(url) or url
    mode = message.get('mode', 'video')
    if mode not in MODES:
        raise ValueError('无效的下载模式')
    quality = str(message.get('quality', 'best'))
    if quality != 'best' and not (quality.isascii() and quality.isdigit() and 1 <= int(quality) <= 16384):
        raise ValueError('无效的画质选择')
    cookies = message.get('cookies', 'none')
    if cookies not in ('none', 'chrome', 'edge', 'firefox'):
        raise ValueError('无效的浏览器登录来源')
    limit = '' if quality == 'best' else '[height<=%s]' % quality
    captions = mode in ('subtitles', 'audio_subtitles')
    asset = message.get('xAsset')
    worker = [str(ROOT / 'host.py'), '--media'] if captions or bilibili_page(url) or asset is not None else ['-m', 'yt_dlp']
    if asset is not None:
        url = x_post_url(url)
        if not url or not isinstance(asset, str) or not re.fullmatch(r'(?:ext_tw_video|amplify_video|tweet_video)/\d{1,32}', asset, re.ASCII):
            raise ValueError('无效的 X 视频来源')
        worker.extend(['--x-asset', asset])
    elif captions and x_asset(url):
        post = x_post_url(message.get('xPost'))
        if post:
            worker.extend(['--x-post', post])
    args = [sys.executable, *worker, '--ignore-config', '--no-playlist', '--no-colors', '--newline',
            '--no-warnings', '--socket-timeout', '30', '--retries', '3', '--fragment-retries', '3',
            '--js-runtimes', 'node:' + (shutil.which('node') or '/usr/local/bin/node'),
            '--no-overwrites', '--windows-filenames',
            '--paths', str(output), '--output', '%(title).120B [%(id)s].%(ext)s',
            # --print implies --quiet, which hides every progress line unless
            # --progress is explicit and leaves the popup stuck on "解析网站视频".
            '--progress', '--progress-delta', '0.5',
            '--progress-template', 'download:LUFFY_PROGRESS:%(progress)j',
            '--progress-template', 'postprocess:LUFFY_POST:%(progress.postprocessor)s:%(progress.status)s',
            '--print', 'before_dl:LUFFY_META:%(title)j',
            '--print', 'after_move:LUFFY_FILE:%(filepath)j', '--no-simulate',
            '--match-filter', '!is_live']
    if mode == 'video':
        args.extend(['--format', 'bv*%s+ba/b%s' % (limit, limit), '--merge-output-format', 'mp4/mkv'])
    elif mode == 'subtitles':
        args.extend(['--skip-download', '--ignore-no-formats-error'])
    else:
        args.extend(['--format', 'ba/b', '--extract-audio', '--audio-format', 'm4a', '--audio-quality', '192K'])
    if captions:
        args.extend(['--write-subs', '--write-auto-subs', '--sub-format', 'srt/vtt/best', '--convert-subs', 'srt'])
        if urlparse(url).hostname in ('youtube.com', 'www.youtube.com', 'm.youtube.com', 'youtu.be'):
            args.extend(['--extractor-args', 'youtube:skip=translated_subs', '--sleep-subtitles', '2'])
    if mode == 'audio_subtitles':
        # A failed caption request must not abort the audio download.
        args.append('--ignore-errors')
    if cookies != 'none':
        args.extend(['--cookies-from-browser', cookies])
    args.extend(['--', url])
    return args


def terminate(job):
    job['cancelled'] = True
    process = job.get('process')
    if process and process.poll() is None:
        try:
            os.killpg(process.pid, signal.SIGTERM)
            try:
                process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                os.killpg(process.pid, signal.SIGKILL)
        except ProcessLookupError:
            pass


def output_format(message):
    fmt=message.get('format', 'mp4')
    if fmt not in ('mp4', 'mkv', 'original'):
        raise ValueError('无效的输出格式')
    return fmt


def convert_file(source, fmt, job, ident, work):
    source=Path(source)
    if fmt == 'original':
        return source
    probe=json.loads(subprocess.check_output(['ffprobe','-v','error','-show_streams','-show_format','-of','json',str(source)], timeout=30))
    streams=probe.get('streams',[])
    videos=[x for x in streams if x.get('codec_type')=='video']
    audios=[x for x in streams if x.get('codec_type')=='audio']
    if not videos:
        raise ValueError('没有找到视频轨道')
    video_copy=all(x.get('codec_name')=='h264' and x.get('pix_fmt')=='yuv420p' for x in videos)
    audio_copy=all(x.get('codec_name')=='aac' for x in audios)
    if fmt=='mp4' and source.suffix.lower()=='.mp4' and video_copy and audio_copy:
        return source
    output=Path(work)/('converted.'+fmt)
    args=['ffmpeg','-hide_banner','-loglevel','error','-nostdin','-y','-i',str(source),'-map','0:v:0','-map','0:a:0?']
    if fmt=='mkv':
        args += ['-c','copy']
    else:
        args += ['-c:v','copy'] if video_copy else ['-c:v','libx264','-preset','veryfast','-crf','20','-pix_fmt','yuv420p']
        args += ['-c:a','copy'] if audio_copy else ['-c:a','aac','-b:a','192k']
        args += ['-movflags','+faststart']
    args += ['-progress','pipe:1','-nostats',str(output)]
    duration=float(probe.get('format',{}).get('duration') or 0)
    send({'event':'job','id':ident,'patch':{'status':'converting','progress':0,'detail':'转换为兼容 MP4（H.264 / AAC）' if fmt=='mp4' else '无损封装为 MKV'}})
    with tempfile.TemporaryFile(mode='w+') as errors:
        process=subprocess.Popen(args,stdout=subprocess.PIPE,stderr=errors,text=True,start_new_session=True)
        job['process']=process
        if job['cancelled']: terminate(job)
        for line in process.stdout:
            if line.startswith('out_time_us=') and duration:
                try: progress=min(99,round(int(line.strip().split('=')[1])/1e6/duration*100))
                except ValueError: continue
                send({'event':'job','id':ident,'patch':{'status':'converting','progress':progress}})
        code=process.wait()
        process.stdout.close()
        if job['cancelled']: raise RuntimeError('已取消')
        if code: errors.seek(0);raise RuntimeError('格式转换失败：'+errors.read()[-800:])
    if not output.is_file() or output.stat().st_size<100:raise RuntimeError('格式转换未生成有效文件')
    return output


def publish_file(source, name):
    dest=OUTPUT/name
    # Reserve destination atomically so concurrent jobs never overwrite a file.
    i=1
    while True:
        try:
            fd=os.open(dest,os.O_WRONLY|os.O_CREAT|os.O_EXCL,0o644);os.close(fd);break
        except FileExistsError:
            dest=OUTPUT/(Path(name).stem+f' ({i})'+Path(name).suffix);i+=1
    try: shutil.move(str(source),str(dest))
    except Exception: dest.unlink(missing_ok=True);raise
    return dest


def preview_metadata(message):
    url=validate_url(message.get('url'))
    url=bilibili_page(url) or url
    args_for(message) # Validate the explicit cookie choice too.
    worker = [str(ROOT / 'host.py'), '--media'] if bilibili_page(url) else ['-m', 'yt_dlp']
    args=[sys.executable,*worker,'--ignore-config','--no-playlist','--skip-download','--dump-single-json','--no-warnings','--socket-timeout','15','--retries','1','--js-runtimes','node:'+(shutil.which('node') or '/usr/local/bin/node')]
    if message.get('cookies','none')!='none':args+=['--cookies-from-browser',message['cookies']]
    args+=['--',url]
    try:
        result=subprocess.run(args,capture_output=True,text=True,timeout=70)
    except subprocess.TimeoutExpired:
        raise ValueError('预览解析超时，请稍后重试') from None
    if result.returncode:raise ValueError(download_error(result.stderr, '无法解析预览'))
    data=json.loads(result.stdout)
    if data.get('_type') in ('playlist','multi_video'):raise ValueError('请使用单个视频链接预览')
    formats=[f for f in data.get('formats',[]) if f.get('url','').startswith(('http://','https://')) and f.get('vcodec') != 'none' and (f.get('height') or f.get('vcodec')) and not f.get('has_drm') and f.get('ext') in ('mp4','webm')]
    formats.sort(key=lambda f:(f.get('acodec')=='none' and not f.get('manifest_url'),(f.get('height') or 0)>720, not str(f.get('vcodec','')).startswith(('avc','h264')), abs((f.get('height') or 360)-480)))
    selected=formats[0] if formats else None
    headers={k.lower():v for k,v in (selected or {}).get('http_headers',data.get('http_headers',{})).items() if k.lower() in ('referer','origin','authorization')}
    return {'qualities':sorted({int(f['height']) for f in formats if isinstance(f.get('height'),(int,float)) and 1 <= f['height'] <= 16384},reverse=True),'title':data.get('title','视频预览')[:300],'duration':data.get('duration'),'poster':data.get('thumbnail'),'url':(selected.get('manifest_url') if selected.get('acodec')=='none' and 'm3u8' in selected.get('protocol','') else selected.get('url')) if selected else None,'type':'hls' if selected and 'm3u8' in selected.get('protocol','') else 'file','headers':headers,'page':url}


RESTRICTIONS = {
    'limited': '网站暂时限制了请求，请稍后重试',
    'login': '网站要求登录或验证，请确认访问权限后选择已登录的浏览器重试',
}


def site_restriction(raw):
    text = raw.lower()
    if any(s in text for s in ('rate limit', 'too many requests', 'http error 429', 'http error 412')):
        return 'limited'
    if any(s in text for s in ('login required', 'sign in', 'log in', 'http error 403', 'confirm you')):
        return 'login'
    return None


def download_error(raw, fallback):
    # Login challenges often include generic instructions mentioning cookies.
    # Do not report a cookie read failure for an anonymous request.
    if 'LUFFY_X_ASSET_NOT_FOUND' in raw:
        return '原帖中未能匹配观看过的 X 视频，请重新打开并播放该视频'
    restriction = site_restriction(raw)
    if restriction:
        return RESTRICTIONS[restriction]
    text = raw.lower()
    if 'cookie' in text or 'keychain' in text:
        return '无法读取浏览器登录信息，请确认浏览器选择或改用未登录模式'
    if 'format is not available' in text:
        return '所选画质或音轨不可用，请换用最佳画质或确认视频权限'
    if 'ffmpeg' in text or 'ffprobe' in text:
        return '媒体处理失败，请检查本机 FFmpeg 和 FFprobe'
    return fallback


def check_tracks(path, audio_only):
    data = json.loads(subprocess.check_output([
        'ffprobe', '-v', 'error', '-show_entries', 'stream=codec_type,duration',
        '-of', 'json', str(path)], timeout=30, stderr=subprocess.DEVNULL))
    tracks = {s['codec_type']: s for s in data.get('streams', [])}
    if 'audio' not in tracks:
        raise ValueError('未检测到音轨，请确认视频权限后重新下载')
    if audio_only:
        if path.suffix.lower() != '.m4a' or 'video' in tracks:
            raise ValueError('音频提取失败，未生成纯音频 M4A')
        return
    if 'video' not in tracks:
        raise ValueError('未检测到视频轨道')
    audio = float(tracks['audio'].get('duration') or 0)
    video = float(tracks['video'].get('duration') or 0)
    if audio and video and audio + 2 < video:
        raise ValueError('下载的音轨不完整，请重新下载')


CUE_TIMING = re.compile(
    r'^(?:(\d+):)?([0-5]\d):([0-5]\d)[.,](\d{3})\s+-->\s+'
    r'(?:(\d+):)?([0-5]\d):([0-5]\d)[.,](\d{3})(?:\s+.*)?$')


def caption_lines(path):
    # Require a positive interval followed by visible text in the same cue.
    # WEBVTT headers, empty timestamps and HTML error pages are not captions.
    active = False
    with path.open(encoding='utf-8-sig', errors='replace') as stream:
        for line in stream:
            line = line.strip()
            timing = CUE_TIMING.fullmatch(line)
            if timing:
                parts = tuple(map(int, timing.groups('0')))
                active = parts[:4] < parts[4:]
            elif not line:
                active = False
            elif active:
                text = html.unescape(re.sub(r'<[^<>]*>', '', line)).strip(' \t\xa0\u200b\ufeff')
                if text:
                    yield text


def has_caption_text(path):
    return next(caption_lines(path), None) is not None


TEXT_LIMIT = 32000  # Even escaped non-BMP text stays below the bridge's 1 MiB limit.


def plain_captions(path):
    lines = []
    length = 0
    for line in caption_lines(path):
        # YouTube rolling captions repeat the previous line in the next cue.
        if lines and lines[-1] == line:
            continue
        length += len(line) + bool(lines)
        lines.append(line[:TEXT_LIMIT])
        if length > TEXT_LIMIT:
            break
    return {'text': '\n'.join(lines)[:TEXT_LIMIT], 'truncated': length > TEXT_LIMIT}


def caption_file(work, *, text_only=False):
    # --skip-download may omit after_move. Only inspect this job's finished files.
    for extension in ('srt', 'vtt'):
        for path in work.glob('*.' + extension):
            if path.is_symlink() or not path.is_file():
                continue
            if text_only and path.stat().st_size > 8 * 1024 * 1024:
                raise ValueError('字幕文件过大，请改用字幕下载')
            if has_caption_text(path):
                return path
    return None


def download(message, job, *, text_only=False):
    ident = message['jobId']
    def update(patch):
        if not text_only:
            send({'event': 'job', 'id': ident, 'patch': patch})

    last_error = ''
    saved = []
    captions_available = False
    restriction = None
    work=None
    try:
        fmt=output_format(message)
        if not text_only:
            OUTPUT.mkdir(parents=True, exist_ok=True)
        work=Path(tempfile.mkdtemp(prefix='.luffy-',dir=None if text_only else OUTPUT))
        args = args_for(message,work)
        mode = message.get('mode', 'video')
        detail = {'video': '本机助手下载中 · 音视频可能分轨下载', 'audio': '下载音频中',
                  'subtitles': '下载字幕中', 'audio_subtitles': '下载音频与字幕中'}[mode]
        if job['cancelled']:
            raise RuntimeError('已取消')
        update({'status': 'preparing', 'detail': '解析网站视频'})
        process = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                   encoding='utf-8', errors='replace', start_new_session=True)
        job['process'] = process
        if job['cancelled']:
            terminate(job)
        for line in process.stdout:
            if line.startswith('LUFFY_PROGRESS:'):
                try:
                    p = json.loads(line.split(':', 1)[1])
                    size = p.get('downloaded_bytes') or 0
                    total = p.get('total_bytes') or p.get('total_bytes_estimate') or 0
                    update({'status': 'downloading', 'bytes': size,
                         'progress': min(98, round(size / total * 100)) if total else 0,
                         'detail': detail})
                except (ValueError, TypeError):
                    pass
            elif line.startswith('LUFFY_META:'):
                title = json.loads(line.split(':', 1)[1])
                if isinstance(title, str):
                    update({'title':title[:300]})
            elif line.startswith('LUFFY_CAPTIONS:'):
                signal = line.split(':', 1)[1].strip()
                if signal in ('available', 'lookup_failed'):
                    captions_available = True
                elif signal in RESTRICTIONS:
                    restriction = signal
            elif line.startswith('LUFFY_FILE:'):
                path = Path(json.loads(line.split(':', 1)[1])).resolve()
                if path.parent == work.resolve() and path.is_file() and path.stat().st_size:
                    saved.append(path)
            elif line.startswith('ERROR:'):
                last_error = line.strip()[:1200]
            elif line.startswith('LUFFY_POST:'):
                processor, _, state = line.strip().partition(':')[2].partition(':')
                if state != 'started':
                    continue
                if mode == 'video' and (processor == 'Merger' or processor.startswith('Fixup')):
                    update({'status': 'merging', 'detail': 'FFmpeg 合并音视频'})
                elif processor == 'ExtractAudio':
                    update({'status': 'converting', 'detail': '提取音频中'})
        code = process.wait()
        process.stdout.close()
        if job['cancelled']:
            raise RuntimeError('已取消')
        if code and not (mode == 'audio_subtitles' and saved):
            fallback = '字幕下载失败，请稍后重试' if mode == 'subtitles' else '下载失败，请确认视频可用、非直播且本机助手已更新'
            raise ValueError(download_error(last_error, RESTRICTIONS.get(restriction, fallback)))
        outputs = []
        detail = '文件已保存'
        if mode != 'subtitles':
            if not saved:
                raise ValueError('没有生成媒体文件，请确认视频可用且非直播')
            source = saved[0]
            if mode == 'video':
                converted = convert_file(source, fmt, job, ident, work)
                if bilibili_page(message['url']):
                    check_tracks(converted, audio_only=False)
                outputs.append((converted, source.stem + converted.suffix))
            else:
                check_tracks(source, audio_only=True)
                outputs.append((source, source.name))
        if mode in ('subtitles', 'audio_subtitles'):
            subtitle = caption_file(work, text_only=text_only)
            if subtitle:
                if text_only:
                    return plain_captions(subtitle)
                outputs.append((subtitle, subtitle.name))
            else:
                reason = '未获得有效字幕，请稍后重试' if captions_available else NO_SUBTITLES
                cause = restriction or site_restriction(last_error)
                if cause:
                    reason = '字幕未保存。' + RESTRICTIONS[cause]
                if mode == 'subtitles':
                    raise ValueError(reason)
                detail = '音频已保存。' + reason
        if job['cancelled']:
            raise RuntimeError('已取消')
        files = []
        for path, name in outputs:
            try:
                files.append(publish_file(path, name))
            except OSError:
                if not files:
                    raise
                detail = '音频已保存。字幕文件保存失败，请检查磁盘空间和目录权限'
        send({'event':'job', 'id':ident, 'patch':{
            'status':'complete', 'progress':100, 'path':str(files[0]), 'paths':list(map(str, files)),
            'filename':files[0].name, 'detail':detail, 'bytes':sum(f.stat().st_size for f in files)}})
    except Exception as e:
        if text_only:
            if job['cancelled']:
                raise ValueError('提取字幕超时或已取消，请稍后重试') from None
            raise
        send({'event':'job','id':ident,'patch':{'status':'cancelled' if job['cancelled'] else 'error','error':'' if job['cancelled'] else str(e)[:1200]}})
    finally:
        if work:shutil.rmtree(work,ignore_errors=True)
        with JOB_LOCK:
            JOBS.pop(ident, None)


def convert_existing(message,job):
    ident=message['jobId'];work=None
    try:
        source=Path(message['path']).resolve()
        if not source.is_relative_to(OUTPUT.resolve()) or not source.is_file():raise ValueError('文件不属于 Luffy 下载目录')
        work=Path(tempfile.mkdtemp(prefix='.luffy-convert-',dir=OUTPUT))
        converted=convert_file(source,'mp4',job,ident,work)
        if job['cancelled']:raise RuntimeError('已取消')
        final=source if converted==source else publish_file(converted,source.stem+'.mp4')
        send({'event':'job','id':ident,'patch':{'status':'complete','progress':100,'path':str(final),'detail':'MP4 转换完成，原文件已保留'}})
    except Exception as e:
        send({'event':'job','id':ident,'patch':{'status':'cancelled' if job['cancelled'] else 'error','error':'' if job['cancelled'] else str(e)}})
    finally:
        if work:shutil.rmtree(work,ignore_errors=True)
        with JOB_LOCK:JOBS.pop(ident,None)


def subtitle_text(message):
    # Reuse the download worker but never accept a path, expose progress,
    # publish a file or outlive the 85 s browser / 90 s bridge deadlines.
    ident = str(uuid.uuid4())
    job = {'cancelled': False}
    with JOB_LOCK:
        if len(JOBS) >= 2:
            raise ValueError('本机助手最多同时下载两个任务')
        JOBS[ident] = job
    timer = threading.Timer(75, terminate, args=(job,))
    timer.start()
    try:
        return download({**message, 'jobId': ident, 'mode': 'subtitles'}, job, text_only=True)
    finally:
        timer.cancel()


def handle(message):
    request_id = message.get('requestId')
    try:
        action = message.get('type')
        if action == 'status':
            import yt_dlp.version
            result = {'version':yt_dlp.version.__version__, 'ffmpeg':bool(shutil.which('ffmpeg')), 'output':str(OUTPUT), 'modes':MODES, 'xAsset': True}
        elif action == 'preview':
            result=preview_metadata(message)
        elif action == 'subtitleText':
            result=subtitle_text(message)
        elif action in ('start','convert'):
            if action=='start':
                args_for(message)
                output_format(message)
            ident = message.get('jobId')
            if not isinstance(ident, str) or not re.fullmatch(r'[a-zA-Z0-9-]{1,80}', ident):
                raise ValueError('无效的任务编号')
            with JOB_LOCK:
                if len(JOBS) >= 2 or ident in JOBS:
                    raise ValueError('本机助手最多同时下载两个任务')
                job = {'cancelled':False}
                JOBS[ident] = job
            threading.Thread(target=download if action=='start' else convert_existing, args=(message, job), daemon=True).start()
            result = True
        elif action == 'cancel':
            with JOB_LOCK:
                job = JOBS.get(message.get('jobId'))
            if job:
                terminate(job)
            result = True
        elif action == 'show':
            path = Path(message.get('path', '')).resolve()
            if not path.is_relative_to(OUTPUT.resolve()) or not path.is_file():
                raise ValueError('文件不存在或不属于 Luffy 下载目录')
            subprocess.Popen(['/usr/bin/open', '-R', str(path)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            result = True
        else:
            raise ValueError('未知操作')
        send({'requestId':request_id, 'ok':True, 'value':result})
    except Exception as e:
        send({'requestId':request_id, 'ok':False, 'error':str(e)})


PREVIEW_LOCK=threading.Lock()
def preview_request(message):
    try:handle(message)
    finally:PREVIEW_LOCK.release()

def main():
    from bridge import Bridge
    bridge = None
    try:
        while True:
            header = sys.stdin.buffer.read(4)
            if not header:
                break
            if len(header) != 4:
                break
            length = struct.unpack('<I', header)[0]
            if length > 1024 * 1024:
                break
            raw = sys.stdin.buffer.read(length)
            if len(raw) != length:
                break
            message=json.loads(raw)
            if message.get('type') in ('mcpStatus', 'mcpControl'):
                try:
                    if message['type'] == 'mcpControl':
                        if not isinstance(message.get('enabled'), bool):
                            raise ValueError('无效的 MCP 开关')
                        if message['enabled'] and bridge is None:
                            bridge = Bridge(send)
                        elif not message['enabled'] and bridge is not None:
                            bridge.close()
                            bridge = None
                    launcher = ROOT / 'launch-mcp.sh'
                    if not launcher.is_file():
                        raise ValueError('请更新本机助手以安装 MCP 服务')
                    result = {'running': bridge is not None, 'config': {'mcpServers': {'luffy-video': {'command': str(launcher)}}}}
                    send({'requestId': message.get('requestId'), 'ok': True, 'value': result})
                except Exception as e:
                    send({'requestId': message.get('requestId'), 'ok': False, 'error': str(e)})
                continue
            if message.get('type') == 'mcpResponse':
                if bridge: bridge.resolve(message)
                continue
            if message.get('type')=='preview':
                if not PREVIEW_LOCK.acquire(blocking=False):send({'requestId':message.get('requestId'),'ok':False,'error':'已有预览正在解析，请稍后重试'})
                else:threading.Thread(target=preview_request,args=(message,),daemon=True).start()
            elif message.get('type') == 'subtitleText':
                threading.Thread(target=handle, args=(message,)).start()
            else:handle(message)
    finally:
        if bridge: bridge.close()
        for job in list(JOBS.values()):
            terminate(job)


if __name__ == '__main__':
    if sys.argv[1:2] == ['--media']:
        sys.exit(media_worker(sys.argv[2:]))
    main()
