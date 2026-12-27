# ASMR Player

**简体中文** · [English](README.md) · [日本語](README.ja.md)

面向 Windows 的目录式音视频播放器，支持悬浮 VTT 字幕、可选字幕翻译与全屏图片播放。工具界面可即时切换 **中文、英文、日本語**。

## 功能

- 音频库下的一级文件夹作为项目；浏览多级子目录，自然排序播放 WAV / MP3 / MP4。
- 自动读取封面；也可在可拖动、滚轮浏览的图片窗口中选择项目封面和独立播放背景。
- 后台／最小化时显示置顶、可拖动 VTT 字幕，调整字体字号，`Ctrl+Alt+S` 一键显隐。
- 内嵌 MP4 播放；视频期间关闭外部和内封字幕，切回音频后恢复字幕偏好。
- 音频期间显示封面或自选图片；可打开／退出图片全屏，悬浮字幕保持在图片上方。
- 可选接入独立 LunaTranslator 服务，将 VTT 翻译成**当前界面选择的语言（中／日／英）**并分别缓存；支持 `【日文版】` 项目预翻译。
- 缓存目录和缩略图、恢复播放位置，保留原媒体和原字幕。

## 环境要求

- Windows 10/11，64 位。
- 带 Tkinter 的 **Python 3.10–3.12 x64**。音频后端仍使用 `audioop`，暂不支持 Python 3.13+。
- 自动翻译为可选功能，需要 LunaTranslator 及网络。所选在线引擎会接收字幕文字，音频和图片留在本地。

仓库为**源码发行版**，不包含第三方运行程序、Python 二进制依赖、个人媒体或预编译播放器。

## 安装与启动

下载并解压仓库，在其目录中打开 PowerShell：

```powershell
.\setup.ps1
.\start.cmd
```

也可以手动安装，无需激活虚拟环境：

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe run.py
```

右上角语言按键可切换中文／英文／日文并保存选择，无需停止播放。文件名与路径保持不变；开启自动翻译时，字幕会翻译成当前选择的界面语言，原字幕文件保留。

## 目录结构

```text
音频库/
  项目 A/
    图片/cover.png
    第一章/
      01.wav
      01.vtt
      02.mp3
      02.mp3.vtt
    视频/demo.mp4
  【日文版】项目 B/
    音轨/01.wav
    音轨/01.wav.vtt
```

选择音频库根目录，进入项目，再单击音视频文件开始播放。文件名下显示播放进度和次数。启动时可在 4 秒内确认继续上次播放，超时不会自动播放。默认在同一目录内连播，最后一集后停止；不遍历链接和重解析点。

字幕支持 `音轨.vtt` 与 `音轨.wav.vtt`／`音轨.mp3.vtt`，按当前目标语言优先使用 `.zh.vtt`、`.ja.vtt` 或 `.en.vtt` 译文；旧版 `luna_*.vtt` 仅作为中文译文。VTT 使用 UTF-8 编码，显示文字和时间轴，忽略复杂定位样式。

## 图片与快捷键

项目内点击“更换封面”或“更换播放图片”，可选封面或独立背景；“播放图片”开关控制图片效果。“图片全屏”、双击图片或 `F11` 进入图片全屏，`Esc`／`F11` 退出。选择保存在本地。

| 操作 | 快捷键 |
| --- | --- |
| 暂停／继续 | 空格 |
| 后退／前进 5 秒 | ←／→ |
| 全屏／图片全屏 | F11 |
| 退出全屏／图片模式 | Esc |
| 悬浮字幕显隐（后台也可用） | Ctrl+Alt+S |

## 可选字幕翻译

```powershell
.\setup.ps1 -WithTranslator
# 已完成普通安装时也可单独运行：
.venv\Scripts\python.exe scripts\install_luna.py
```

安装脚本从 [LunaTranslator 官方项目](https://github.com/HIllya51/LunaTranslator) 的下载入口获取 Windows 包，放入忽略上传的 `tools/` 并记录 SHA-256；官方程序文件保持原样。播放器通过用户扩展连接仅监听 `127.0.0.1:22333` 的独立服务。

开启“自动翻译 → 所选语言”，选择 Google 或 Bing；自动判定有歧义时手动指定原文语言。翻译目标默认跟随界面：**中文→简体中文、日文→日文、英文→英文**。切换时取消旧任务并读取相应语言缓存；已经是目标语言的字幕直接显示。未完成部分和翻译失败时继续显示原文；在线接口可能限流或失效。

一级目录以 `【日文版】` 开头时，自动递归寻找 VTT 并按日语预翻译，可暂停／继续；没有 VTT 的项目跳过。此流程不解析 TXT/PDF 台本，也不从音频生成字幕。详见[翻译说明](docs/TRANSLATION.md)。

### 从音频生成字幕

运行 `.\setup.ps1 -WithSpeech -WithTranslator` 安装组件。在「工具设置」中点「批量生成字幕」，即可处理书架当前显示的项目，或正在浏览的单个项目。faster-whisper 在本机 CPU 上识别人声，首次使用会下载多语言模型。以 `音轨.wav` 为例，带时间轴的原文保存在 `音轨.wav.vtt`，LunaTranslator 生成的简体中文保存在 `音轨.wav.zh.vtt`。已有字幕会保留。翻译失败后可进入同一项目重新运行，继续翻译已保存的原文。同一项目中配对成功的音效版本会复用无音效版的字幕。


## 本地数据

`data/` 保存设置、目录缓存、缩略图、自选封面／背景及翻译缓存，已被 Git 忽略。源码发布包排除个人路径、媒体、第三方下载和运行缓存。可选的手动 VTT 导入会按任务选定语言另存译文文件，保留原字幕。

## 开发与测试

```powershell
.venv\Scripts\python.exe -m unittest discover -s tests -v
.venv\Scripts\python.exe scripts\check_i18n_gui.py
```

单元测试离线执行，不需要 Luna。GUI 检查使用临时中性素材；部分视频检查需要 PATH 中的 `ffmpeg`，实际翻译检查会请求在线引擎，需手动运行。详见[贡献说明](CONTRIBUTING.md)。

## 许可证与发布

采用 [GPL-3.0-or-later](LICENSE)，第三方组件保留各自许可证，详见[第三方说明](THIRD_PARTY_NOTICES.md)。[发布说明](docs/RELEASING.md) 提供源码打包和 GitHub 上传步骤。
