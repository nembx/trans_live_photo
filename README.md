# MotionFrame（Python）

本地视频转动态照片工具，可选择两种输出格式：

| 格式 | 输出 | 适用场景 |
| --- | --- | --- |
| Apple Live Photo | `live-photo-apple.zip`（JPG + MOV） | iPhone、iPad、macOS「照片」 |
| Google Motion Photo | `motion-photo-google.jpg`（内嵌 MP4） | Google 相册及兼容安卓设备 |

## 跨平台前置条件

项目由 [uv](https://docs.astral.sh/uv/) 管理虚拟环境，支持 macOS、Windows 和 Linux，要求 Python 3.10–3.12。

安装 FFmpeg（其中会同时提供 `ffmpeg` 和 `ffprobe`）：

| 系统 | 安装命令 |
| --- | --- |
| macOS | `brew install ffmpeg` |
| Windows | `winget install Gyan.FFmpeg` |
| Ubuntu / Debian | `sudo apt install ffmpeg` |

安装后重新打开终端，确认 `ffmpeg` 和 `ffprobe` 已位于 `PATH`：

```bash
ffmpeg -version
ffprobe -version
```

如使用自定义路径，可设置 `MOTIONFRAME_FFMPEG` 与 `MOTIONFRAME_FFPROBE` 环境变量。

## 启动

```bash
uv venv --python 3.12
uv run app.py
```

Windows PowerShell 也可以使用相同的 `uv` 命令。访问 <http://127.0.0.1:4173>。

视频只在本机临时目录处理，下载完成后自动清理。

## 导入提示

- Apple：解压 ZIP，并将 `live-photo.jpg` 与 `live-photo.mov` 同时导入「照片」。
- Google：直接导入生成的单个 JPG 文件。不同相册应用的 Motion Photo 支持可能不同。
