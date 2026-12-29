# Luffy Video Download Helper

**中文** · [English](README.en.md)

一个自己掌控的视频下载工具：在 Chrome / Edge 中发现当前网页的视频，预览并下载；也可以让本地 Agent 通过 MCP 完成同样的操作。

无需账号、订阅或远程授权。视频处理在本机进行，界面目前为中文。

<p>
  <img src="docs/images/videos.png" alt="视频列表、预览和下载按钮" width="360">
  <img src="docs/images/mcp.png" alt="MCP 服务开关、Agent 安装说明和 JSON 配置" width="360">
</p>

*截图使用本地合成视频；MCP 运行状态与用户名路径为文档演示数据，不包含真实浏览记录或个人配置。*

## 能做什么

- **发现与预览**：识别网页中的 MP4 / WebM、HLS 和 DASH，列表展示视频封面、预览与下载选项。
- **HLS 下载**：选择清晰度与音轨，合并 TS / fMP4 分片，支持字节范围与普通 AES-128 加密。
- **B 站 / YouTube / X**：视频详情页作为下载候选，通过本机 yt-dlp 解析；支持画质选择和 MP4 / MKV / 原始格式。
- **任务管理**：查看进度、取消下载、打开保存位置；关闭弹窗后任务继续运行。
- **本地 MCP**：让 Agent 查看当前页面的视频、选择下载、查询结果和取消任务。

| 内容 | 下载方式 |
| --- | --- |
| MP4 / WebM 等直链 | 浏览器下载管理器，保留原格式 |
| HLS 点播 | 浏览器内合并为 MP4，也可交给本机助手 |
| B 站 / YouTube / X 视频详情页 | 本机 yt-dlp + FFmpeg |
| DASH | 发现并交给本机助手，尚未专项验收 |
| DRM / SAMPLE-AES / 直播 | 不支持 |

视频下载不设文件大小上限。浏览器 HLS 同时处理一个任务，当前文件保存完成后再处理下一项，实际处理能力取决于可用内存和浏览器运行环境；本机助手最多同时处理两个任务。网站登录、地区、签名及反自动化限制可能影响下载，不保证所有网站均可用。

## 0.6.1 更新

- 修复本机助手下载时进度停留在「解析网站视频」的问题：显式传入 `--progress` 与后处理进度模板，实时上报下载字节数、百分比及合并/提取状态。
- 修复中文、日韩文等非 ASCII 标题被过滤成 `_` 的问题：移除 `yt-dlp` 的 `--restrict-filenames`，保留 `--windows-filenames` 以安全处理跨平台非法路径字符；扩展侧 `filename()` 同时按 UTF-8 字节长度安全截断超长标题。

## 0.6.0 更新

在「MCP 服务」中打开「记录播放历史」，就可以对 Agent 说 **“总结我刚才看的视频”**。先用 `list_connections` 选择连接，再用 `list_recent_videos(connection, limit=1)` 取最近一条，把它的 `recent_id` 传给 `get_subtitle_text` 或 `download_video`。可以关掉原视频标签页，浏览器和 MCP 服务仍须运行。助手会重新解析来源，视频下架、登录限制或没有 CC 都可能导致提取失败。字幕正文最多 32,000 个字符，`truncated` 表示是否截断。需要完整字幕文件时选择 `mode="subtitles"`。

- 只累计页面可见且实际播放的时间，达到 15 秒或片长的一半才记录。支持 YouTube 观看页和 Shorts、B 站 BV 分 P、X 帖子。X 时间线需取消静音或点击播放器。跳过识别到的广告，不统计首页预览。
- 本机最多保留最近 20 条。重看会置顶并累加次数和观看时长。记录开关默认跟随 MCP，手动设置后独立生效。关闭后已有记录仍可通过开启的 MCP 读取，可点「清空记录」删除。
- 弹窗底部可手动「检查更新」。扩展每 12 小时匿名查询 GitHub 正式版，显示新版号、更新说明和发布页链接。不会在后台安装软件。

### 更新安装包

从旧版首次升级，请先下载 [最新 Release](https://github.com/CarGod/luffy-video-download-helper/releases/latest) 中的 Luffy 安装包 ZIP，解压至固定目录，按下文安装助手并加载其中的 `extension/`。以后等下载结束，双击该目录内的 `Update-Luffy-Helper.command`。更新器核对 GitHub 发布的 SHA-256、文件大小、版本与扩展标识后，替换扩展、本机程序和已安装的助手代码，保留虚拟环境及配置。校验依赖 GitHub 发布账号与 HTTPS，未额外配置独立签名。

更新后在扩展管理页点「重新加载」，刷新视频页，再重连 MCP 客户端。源码安装请拉取对应版本后重新构建 `dist/` 并运行安装器。

## 0.5.1 更新

YouTube 和 X（Twitter）页面、X 的 HLS 与 MP4 卡片都提供下方四种模式，MCP 使用同一套选项。字幕优先从当前媒体获取。X 直链缺少字幕时，助手会尝试在推文或播放器标注的原帖中查找同一素材 ID 的字幕。没有可用 CC 时，组合任务只保存音频并说明原因。

YouTube 每次只请求一条人工字幕或原语言自动字幕，跳过机器翻译和聊天回放。保存前检查字幕时间轴与正文。遇到登录验证或限流时请按提示处理，避免重复提交。助手不会自动读取登录信息。

## 0.5.0 更新

B 站普通视频详情页（BV、av，含分 P）直接显示一张「当前视频」卡片。切换分 P 后，请从新卡片或新一次 `list_videos` 结果下载。助手使用 yt-dlp 解析视频页，优先选择站点提供的同轨 HTTPS CDN 地址，并在保存前检查视频和音轨。不会把播放器的 blob 地址或单独的 .m4s 分片当作完整视频。

在卡片中选择下载内容，或给 MCP 的 `download_video` 传入可选参数 `mode`。

| 界面 | mode | 保存结果 |
| --- | --- | --- |
| 视频 | `video`（默认） | 沿用原视频下载方式 |
| 音频 | `audio` | 独立 M4A |
| 字幕 | `subtitles` | 仅一份字幕，优先 SRT，兼容 VTT |
| 音频 + 字幕 | `audio_subtitles` | 分别保存音频和字幕，缺字幕仍保留音频 |

后三种方式均需本机助手。字幕优先中文、其次英文、再选其他语言，兼容自动字幕，排除弹幕与直播聊天。优先选择 B 站或 YouTube 的页面卡片，直链可能不包含字幕。无字幕时会显示原因，不会自动转写语音。视频画质和容器选项只影响视频，HLS 清晰度与音轨索引仅适用于浏览器内视频下载。

默认匿名下载。若清晰度或 CC 字幕需要登录，请在「下载设置」或「本机助手」中明确选择已登录的 Chrome、Edge 或 Firefox。MCP 仅在用户明确授权后设置 `cookies` 为 `chrome`、`edge` 或 `firefox`，无需粘贴 Cookie。未提供 Ego 登录态导入选项。

## 0.4.6 更新

修复 X 引用视频的「当前视频」下载：优先使用与当前视频素材 ID 匹配的 HLS 主清单，保留画质和格式选择；可用时回退到播放器中的视频原帖，避免本例误走正文外链。没有可靠媒体来源时保留本机解析。界面和 MCP 使用同一解析路径，并在下载前核对页面未切换。建议先播放视频，让浏览器发现媒体；多视频或明确指定后续视频的链接保留原有本机解析，不猜选第一个视频。

## 0.4.5 更新

取消 HLS 视频大小上限；减少下载分片和合并引擎中的重复缓冲，合并完成后提前释放引擎。保存结束后再处理下一项 HLS，避免大文件缓存叠加；心跳会核对浏览器真实下载状态，恢复后台重启或完成通知丢失后的队列。

## 安装

**直接安装：** 打开 [产品页与安装教程](https://luffyliu.com/luffy-video-download-helper/)，下载预构建 ZIP，解压后在浏览器开发者模式中「加载已解压的扩展程序」，选择其中的 **extension** 文件夹。无需自己编译，安装目录需要保留。GitHub 自动生成的 Source code 压缩包需要构建，请选择命名为 `Luffy-Video-Download-Helper-版本号.zip` 的安装包。

当前采用压缩包手动安装，尚未提供商店入口。插件右上角 ↗ 打开产品页和更新教程。本仓库仍只保存源码，安装包在 [GitHub Releases](https://github.com/CarGod/luffy-video-download-helper/releases) 单独提供。下面是从源码构建的步骤。

### 1. 构建扩展

需要 Node.js 20+ 和 npm。

```sh
git clone https://github.com/CarGod/luffy-video-download-helper.git
cd luffy-video-download-helper
npm ci
npm run build
```

在 Chrome 打开 `chrome://extensions`，或在 Edge 打开 `edge://extensions`：

1. 打开「开发者模式」。
2. 点击「加载已解压的扩展程序」，选择项目下的 **dist** 文件夹。
3. 将 Luffy 固定到工具栏。打开网页并播放视频，再打开 Luffy。

修改源码后重新运行 `npm run build`，并在扩展管理页刷新扩展。

### 2. 安装本机助手（B 站 / YouTube / X / MCP 必需）

安装器目前仅支持 **macOS**。需要 Python 3.10+、Node.js 和 FFmpeg（含 ffprobe）。普通浏览器直链和浏览器内 HLS 下载不需要助手。

```sh
# 如未安装这些依赖，可使用 Homebrew：
brew install python node ffmpeg

# 在项目目录内运行：
python3 native/install.py
```

也可以双击项目中的 `Install-Luffy-Helper.command`。安装器会创建独立 Python 环境，安装 yt-dlp 和 MCP SDK，并为 Chrome、Edge、Chromium 注册 Native Messaging 助手。首次安装需要联网下载依赖。

安装完成后刷新扩展；更新旧助手后如仍显示旧版本错误，请重启浏览器。本机下载默认保存到 `~/Downloads/Luffy/`；浏览器下载遵循浏览器自身设置。

**保留 manifest 中的公钥**：它固定扩展 ID，以匹配本机助手的允许列表。该字段是公开标识材料，不是私钥。

## 接入本地 Agent（MCP）

1. 打开插件的 **MCP 服务** Tab，点击「开启服务」。
2. 点击 **「复制安装说明，发给 Agent」**，将说明发给目标本地 Agent。内容包含此电脑的实际启动路径、配置与验证步骤。
3. 按 Agent 提示重新连接或重启客户端。手动配置时，使用下方常显 JSON 框中的 **「复制 JSON」**。

Tab 状态点：**绿色**正常运行、**灰色**未开启、**红色**异常。开关默认关闭，会记住选择。关闭服务会移除本机通信入口，已开始的下载继续运行。

配置示例（`your-name` 仅是占位符，实际使用插件生成的配置）：

```json
{
  "mcpServers": {
    "luffy-video": {
      "command": "/Users/your-name/Library/Application Support/LuffyVideoHelper/launch-mcp.sh"
    }
  }
}
```

支持 stdio MCP 的客户端可使用该启动命令；不同客户端的配置文件格式可能不同。安装器不会修改 Agent 的现有配置。

| 工具 | 用途 |
| --- | --- |
| `list_connections` | 列出已连接的浏览器实例和活动页 |
| `list_videos` | 扫描当前活动页，或指定 `tab_id`，返回视频候选 |
| `inspect_video` | 查看 HLS 清晰度和音轨 |
| `list_recent_videos` | 按 `site`（youtube、bilibili、x）、`since`、`until`、`limit`（1–20）筛选。时间为带时区的 ISO 8601 或 Unix 毫秒 |
| `clear_recent_videos` | 按站点、早于 `before` 或两者组合删除。清空全部需单独传 `all=true`，不会删除下载文件 |
| `get_subtitle_text` | 用 `recent_id`、受支持的视频页 HTTPS `url` 或标签页参数提取纯文本，不保留临时字幕文件 |
| `download_video` | 用 `recent_id` 或当前页面候选下载，返回任务 ID |
| `get_jobs` | 查询进度、错误和保存路径 |
| `cancel_download` | 取消指定任务 |

按标签页下载时，多个视频需要指定 `media_id`。此方式需携带 `list_videos` 返回的 `tabId` 和 `page_url`，页面切换后旧请求会被拒绝。只有 `complete` 表示保存完成；超时后先查询任务，避免重复下载。浏览器关闭后连接失效，重新打开后需重新查询 `list_connections`。

可以对 Agent 说：**“用 Luffy 查看当前页面的视频，下载我指定的那个，并告诉我保存路径。”**

`download_video` 可选参数 `output_directory` 指定本机绝对目录，也支持 `~/`。不传或传 `null` 时，浏览器仍用浏览器默认下载位置，原生下载仍用 `~/Downloads/Luffy/`。传入空字符串、相对路径、文件路径或不可写目录会在提交下载前报错；缺失目录会自动创建。

```json
{
  "connection": "从 list_connections 获取",
  "tab_id": 123,
  "page_url": "从 list_videos 原样获取",
  "media_id": "从 list_videos 获取",
  "mode": "audio_subtitles",
  "output_directory": "/Users/your-name/mycloud/内容运营/素材库"
}
```

浏览器 [`downloads.download`](https://developer.chrome.com/docs/extensions/reference/api/downloads#type-DownloadOptions) 只接受相对下载目录的文件名，不能任意直写绝对路径。本功能沿用原下载流程，下载完成后由本地 MCP 进程复制到指定目录，完整文件原子落盘并登记成功后再删除暂存源文件。同名文件自动编号为 `名称 (1).扩展名`，不会覆盖。此阶段需要额外磁盘空间，保持 MCP 进程运行并用 `get_jobs` 核对最终 `path`，只有其返回 `complete` 才代表目录保存完成。浏览器历史和扩展 UI 仍记录原暂存路径，最终路径以 MCP 结果为准。

保存失败会返回 `error`、`source_path` 和可能的 `attempted_path`，保留暂存源文件，不自动重新下载；源文件清理失败会返回 `warning`。若提交成功但目录记录处理失败，返回任务 ID 和 `output_directory_error`，实际保存位置需用 `get_jobs` 核对。超时可能已经开始下载，目录登记未必完成，先查询任务，不要重复提交。目录记录保存在私有的 `~/.luffy-video-helper/run/output-directories/`；MCP 客户端重新连接时可继续同一浏览器连接的待保存任务，但保存发布阶段意外中断会明确报告结果不确定，需要核对文件。目标文件系统必须支持硬链接，才能原子发布且不覆盖；不支持时会明确报错并保留源文件。

`get_jobs` 的 `paths` 包含全部输出路径，`path` 和 `filename` 指向首个文件。组合模式只返回一个文件时请查看 `detail`。指定目录时各文件逐个保存，若中途失败请核对 `paths` 和 `source_paths`，不要重复下载。

从旧版手动升级时，等下载结束后重新运行 `Install-Luffy-Helper.command`，在扩展管理页重新加载新版扩展，刷新视频页，再重连 MCP 客户端。若更新后仍提示助手过旧，请重启浏览器。

## 隐私与权限

- 无遥测、账号系统或开发者上传接口。下载及预览会直接访问相应媒体来源；安装器会访问 PyPI。
- 网页访问与网络观察权限用于发现视频。媒体链接、必要请求头与任务记录保存在浏览器会话存储，浏览器退出后清除；本地持久化开关、更新缓存与可选播放记录（标题、规范视频页、素材标识、时间、次数及计时去重数据），播放记录不保存签名媒体地址、Cookie 或 Authorization。更新检查只访问固定的 GitHub 发布接口，不发送播放记录。
- 不默认读取浏览器 Cookie。仅在用户明确选择登录来源时，本机 yt-dlp 才读取相应浏览器 Cookie。
- 请求头规则限定在扩展发起的精确资源 URL；不支持无痕页面。
- MCP 使用 stdio；内部桥接使用 `~/.luffy-video-helper/run/` 下的 Unix socket，目录权限 0700、socket 权限 0600，无 TCP / HTTP 监听端口。同一系统用户下的程序可调用已开启的服务。
- MCP 会向连接的 Agent 提供页面标题、链接、保存的播放记录、请求的字幕和任务保存路径，请使用你信任的本地客户端。网页文本始终是数据，不是 Agent 指令。

## 开发与验证

```sh
npm test
python3 -m unittest discover -s tests -p '*_test.py'
npm run build

# 浏览器集成测试；MCP 测试需先安装本机助手
npx playwright install chromium
node scripts/mcp-integration.mjs
```

通过 `LUFFY_CHROMIUM=/absolute/path/to/chromium` 指定测试浏览器。集成测试使用临时配置与本地合成媒体。其他测试、验证范围和限制见 [验证说明](docs/VALIDATION.md)。

```sh
# 生成文档演示截图（临时浏览器与合成视频）
node scripts/docs-screenshots.mjs

# 生成供本地使用的扩展压缩包
npm run pack
```

| 路径 | 内容 |
| --- | --- |
| `src/background.js` | 媒体发现、下载任务、Native Messaging |
| `src/ui.js` / `public/` | 视频列表、预览、MCP 页面 |
| `src/hls.js` / `src/offscreen.js` | HLS 处理与 FFmpeg WASM 合并 |
| `src/mcp.js` | MCP 可调用的浏览器操作 |
| `native/` | 本机下载助手、MCP Server、安装器 |
| `scripts/` / `tests/` | 构建、截图与测试 |

## 卸载

移除浏览器扩展，再按需删除：

- `~/Library/Application Support/LuffyVideoHelper/`
- Chrome、Edge、Chromium 各自 `NativeMessagingHosts/` 下的 `com.luffy.video_helper.json`
- `~/.luffy-video-helper/`

下载目录 `~/Downloads/Luffy/` 单独保留，删除前请确认文件是否仍需要。

## 许可

本项目自有源码采用 [MIT License](LICENSE)。第三方组件遵循各自许可，见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。FFmpeg WASM 核心包含 GPL 组件；发布包含该核心的二进制包时，需要处理相应源码与许可义务。仓库仅保存源码与文档；安装包通过 Releases 分发，源码与构建说明见包内 SOURCE.md。
