"""User-launched macOS release updater. Never run downloaded installer code."""
import hashlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import stat
import sys
from tempfile import mkdtemp
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener
from zipfile import ZipFile

REPO = 'CarGod/luffy-video-download-helper'
LATEST = f'https://api.github.com/repos/{REPO}/releases/latest'
PRODUCT = 'Luffy-Video-Download-Helper-'
RUNTIME = ('host.py', 'bridge.py', 'mcp_server.py', 'output_directory.py')
MB = 1024 * 1024


class AssetRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        url = urlsplit(newurl)
        if req.full_url == LATEST or url.scheme != 'https' or url.netloc not in (
                'release-assets.githubusercontent.com', 'objects.githubusercontent.com'):
            raise ValueError('下载地址异常')
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def fetch(url, limit):
    request = Request(url, headers={'User-Agent': 'Luffy-Video-Helper-Updater'})
    with build_opener(AssetRedirect()).open(request, timeout=30) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError('下载内容超出大小限制')
    return data


def version(value):
    if not re.fullmatch(r'(?:0|[1-9][0-9]{0,4})(?:\.(?:0|[1-9][0-9]{0,4})){2}', value):
        raise ValueError('无效版本号')
    return tuple(map(int, value.split('.')))


def download(release, number):
    name = f'{PRODUCT}{number}.zip'
    url = f'https://github.com/{REPO}/releases/download/v{number}/{name}'
    assets = [a for a in release['assets'] if a['name'] == name and a['browser_download_url'] == url]
    if len(assets) != 1 or not re.fullmatch('sha256:[0-9a-f]{64}', assets[0].get('digest') or ''):
        raise ValueError('未找到带有 SHA-256 校验值的正式安装包')
    asset = assets[0]
    data = fetch(url, 64 * MB)
    if len(data) != asset['size'] or 'sha256:' + hashlib.sha256(data).hexdigest() != asset['digest']:
        raise ValueError('安装包校验失败')
    return data


def unpack(data, stage, number, key):
    """Extract only the two program directories into a new private directory."""
    prefix = PRODUCT + number
    with ZipFile(io.BytesIO(data)) as archive:
        files = archive.infolist()
        if len(files) > 2048 or sum(m.file_size for m in files) > 128 * MB:
            raise ValueError('安装包过大')
        for item in files:
            parts = item.filename.rstrip('/').split('/')
            kind = stat.S_IFMT(item.external_attr >> 16)
            if (parts[0] != prefix or any(p in ('', '.', '..') or '\\' in p for p in parts)
                    or kind not in (0, stat.S_IFREG, stat.S_IFDIR)):
                raise ValueError('安装包路径异常')
            if item.is_dir() or parts[1:2] not in (['extension'], ['native']):
                continue
            target = stage.joinpath(*parts[1:])
            target.parent.mkdir(parents=True, exist_ok=True)
            with archive.open(item) as source, target.open('xb') as output:
                shutil.copyfileobj(source, output)
    manifest = json.loads((stage / 'extension/manifest.json').read_text())
    if not key or manifest['key'] != key or manifest['version'] != number:
        raise ValueError('扩展标识或版本不匹配')
    for folder, names in [('extension', ('background.js', 'ui.js', 'content.js', 'popup.html')),
                          ('native', (*RUNTIME, 'install.py', 'update.py'))]:
        for name in names:
            path = stage / folder / name
            if not path.is_file() or not path.stat().st_size:
                raise ValueError('安装包缺少文件 ' + name)


def install(root, runtime, data, number, key):
    # Stage on the same volumes as the destinations. Keep configuration, wrappers
    # and the virtual environment in place. Restore replaced files on failure.
    stage = Path(mkdtemp(prefix='.luffy-', dir=root))
    staging = [stage]
    undo = []
    try:
        unpack(data, stage, number, key)
        moves = []
        if runtime.is_symlink():
            raise ValueError('本机助手目录不能是链接')
        if (runtime / 'launch.sh').is_file():
            temp = Path(mkdtemp(prefix='.luffy-', dir=runtime))
            staging.append(temp)
            for name in RUNTIME:
                shutil.copy2(stage / 'native' / name, temp / name)
                moves.append((temp / name, runtime / name))
        moves.extend((stage / name, root / name) for name in ('native', 'extension'))
        for source, dest in moves:
            if dest.is_symlink():
                raise ValueError('不能替换符号链接')
            saved = source.with_name('old-' + dest.name) if dest.exists() else None
            if saved:
                os.replace(dest, saved)
            undo.append((source, dest, saved))
            os.replace(source, dest)
    except BaseException:
        try:
            for source, dest, saved in reversed(undo):
                if dest.exists():
                    os.replace(dest, source)
                if saved:
                    os.replace(saved, dest)
        except OSError:
            paths = ', '.join(map(str, staging))
            staging.clear()
            raise RuntimeError('回滚不完整，已保留备份目录 ' + paths)
        raise
    finally:
        for path in staging:
            shutil.rmtree(path, ignore_errors=True)


def main():
    root = Path(__file__).resolve().parent.parent
    runtime = Path.home() / 'Library/Application Support/LuffyVideoHelper'
    if sys.platform != 'darwin' or (root / '.git').exists() or not (root / 'extension').is_dir():
        raise ValueError('请在 macOS 上从已解压的正式安装包运行更新')
    current = json.loads((root / 'extension/manifest.json').read_text())
    print('正在检查 GitHub 正式版本…')
    release = json.loads(fetch(LATEST, MB))
    tag = release['tag_name']
    if release['draft'] or release['prerelease'] or not tag.startswith('v'):
        raise ValueError('未找到正式版本')
    number = tag[1:]
    if version(number) <= version(current['version']):
        print('当前已是最新版。')
        return
    print(f'正在下载并校验 {tag}…')
    data = download(release, number)
    install(root, runtime, data, number, current['key'])
    print(f'已更新到 {tag}。请在浏览器扩展管理页重新加载 Luffy，并重连 MCP。')


if __name__ == '__main__':
    try:
        main()
    except Exception as error:
        sys.exit(f'更新失败，请稍后重试或从 GitHub 手动下载安装包。{error}')
