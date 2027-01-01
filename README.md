# FFGUI

**FFmpeg 批量视频剪裁工具** —— 一键批量去除视频开头与结尾，流复制无损秒剪，或 libx264 精确重编码。

[![Python](https://img.shields.io/badge/Python-3.8%2B-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Platform](https://img.shields.io/badge/Platform-Windows-0078D6?logo=windows&logoColor=white)](#系统要求)
[![FFmpeg](https://img.shields.io/badge/FFmpeg-required-1B7F2A?logo=ffmpeg&logoColor=white)](https://ffmpeg.org/)
[![License](https://img.shields.io/badge/License-MIT-22C55E)](./LICENSE)

![FFGUI 主图](docs/hero.png)

FFGUI 是一个基于 Python + Tkinter 的单文件图形界面工具，把日常重复的 `ffmpeg` 剪裁命令变成几次点击：
批量导入视频，填写「去除开头 / 去除结尾」的秒数，选择流复制或重新编码，程序会自动逐个处理并输出为
`原文件名-edit.扩展名`。

> **English**: FFGUI is a lightweight Windows GUI for batch-trimming videos with FFmpeg. Trim the beginning and/or
> end of many clips at once — either with lossless stream copy or precise libx264 re-encoding — drag & drop files,
> watch live progress, and get per-file logs. Single Python file, MIT licensed.

---

## 界面预览

![FFGUI 界面](docs/screenshot.png)

---

## 特性

- **批量队列**：一次添加多个视频，自动按文件名自然排序（`2.mp4` 排在 `10.mp4` 之前），逐个处理并汇总成功 / 失败数量。
- **两种剪裁模式**
  - **流复制（Stream Copy）**：不重新编码，速度快、不损画质，几乎瞬间完成。
  - **重新编码（libx264）**：逐帧精确切割，可同时调整分辨率、帧率和视频码率，音频仍然直接复制。
- **精确到毫秒**：支持 `3.5`、`12.345` 或 `00:00:05.25`、`01:02:03` 等时间写法。
- **便捷导入**：按钮多选、右键菜单、`Delete` 键移除；安装可选依赖后支持把文件 / 文件夹直接拖进列表。
- **实时反馈**：解析 `ffmpeg -progress` 输出驱动进度条，日志逐条显示每个文件的处理结果与错误信息。
- **安全退出**：处理中可随时停止，自动终止 ffmpeg 并清理未完成的输出文件；超时长、文件缺失等异常自动跳过。
- **单文件、零重型依赖**：核心只使用 Python 标准库；界面完全中文化，带 `logo.ico` 图标。

---

## 系统要求

| 项目 | 要求 |
| --- | --- |
| 系统 | Windows 10 / 11（代码中使用了 `CREATE_NO_WINDOW` 与 `ffmpeg.exe` / `ffprobe.exe`） |
| Python | 3.8 及以上，需包含 Tkinter（[python.org](https://www.python.org/downloads/windows/) 安装包已自带） |
| FFmpeg | `ffmpeg.exe`、`ffprobe.exe` 及同目录 DLL（用于获取时长、计算去除结尾的位置） |
| 可选依赖 | [`tkinterdnd2`](https://pypi.org/project/tkinterdnd2/) —— 仅拖拽导入功能需要，未安装时其它功能全部可用 |

> 为什么仓库里没有 FFmpeg？FFmpeg 的 Windows 二进制体积很大（上百 MB），且有其自身的许可证，因此不随仓库分发，请按下方步骤自行放置。

---

## 快速开始

```bash
git clone https://github.com/fdfbest/FFGUI.git
cd FFGUI

# 可选：启用拖拽导入
pip install tkinterdnd2

python ffgui.py
```

### 准备 FFmpeg

程序按以下顺序查找 `ffmpeg.exe` / `ffprobe.exe`：

1. 程序所在目录下的 `ffmpeg\bin\`（即项目里的 `FFGUI\ffmpeg\bin\`，打包成 exe 后是 exe 旁边的 `ffmpeg\bin\`）
2. 当前工作目录下的 `ffmpeg\bin\`
3. 系统 `PATH` 环境变量

推荐从以下渠道获取 Windows 构建，把整个 `bin` 文件夹（含 `ffmpeg.exe`、`ffprobe.exe` 以及所有 `.dll`）放到 `FFGUI\ffmpeg\bin\`：

- Gyan Doshi 的构建：<https://www.gyan.dev/ffmpeg/builds/>（`ffmpeg-release-essentials.zip` 即可）
- 或使用 Winget：`winget install Gyan.FFmpeg`（会加入 PATH，同样可被识别）

启动后状态栏会显示已找到的 ffmpeg 路径；如果找不到，程序会弹窗提示。

---

## 使用方法

1. **添加视频**：点击「添加视频文件」多选，或安装 `tkinterdnd2` 后把文件 / 文件夹拖进列表。
   - 拖入文件夹时只收集该文件夹第一层的视频文件；拖拽会替换当前列表，按钮添加则是追加。
2. **填写剪裁时间**（单位：秒，最多 3 位小数；也可以写成 `HH:MM:SS(.ms)` 或 `MM:SS`）：
   - `去除开头`：丢弃视频开头多少秒，可留空。
   - `去除结尾`：从视频末尾去掉多少秒，可留空；填写后需要 `ffprobe` 读取视频时长。
   - 两者至少填写一个，且去除的总时长不能超过视频本身长度（剩余不足 0.05 秒会跳过该文件）。
3. **选择编码方式**
   - `流复制`：只做封装层裁剪，不重编码，速度快、无画质损失。
   - `重新编码`：出现「重新编码参数」面板，可选分辨率（原视频 / 1080P / 720P / 480P / 360P）、帧率（原视频 / 60 / 30 / 24）和视频码率（默认 CRF 23，或 8000k / 5000k / 3000k / 2000k / 1000k / 500k）。
4. **输出目录**：留空则输出到每个原文件所在目录；也可以指定统一目录，不存在会自动创建。
5. **开始处理**：进度条实时显示当前文件的处理进度，日志区逐条输出结果。可随时点击「停止」。

### 输出规则

- 文件名：`原文件名-edit.原扩展名`，例如 `demo.mp4` → `demo-edit.mp4`。
- 已存在同名输出时会被直接覆盖（`ffmpeg -y`），且**不会**修改原始视频文件。
- 失败或被停止的文件会删除残留的半成品输出，不会留下损坏的文件。

---

## 两种模式怎么选？

| | 流复制（copy） | 重新编码（libx264） |
| --- | --- | --- |
| 速度 | 极快，接近硬盘拷贝速度 | 取决于视频时长、分辨率和码率 |
| 画质 | 无损，原样拷贝码流 | 有损（默认 CRF 23，可改码率） |
| 切割精度 | 不重编码，边界受源视频关键帧分布与播放器解码影响，适合秒级粗剪 | 逐帧精确到毫秒，开头结尾更干净 |
| 额外能力 | 无 | 改分辨率 / 帧率 / 码率，适合压缩体积或统一规格 |
| 适用场景 | 去掉片头片尾、广告，快速粗剪 | 需要精准卡点、二次发布或归档压缩 |

两种模式都会用 `-map 0` 保留全部音轨与字幕流、用 `-dn` 丢弃数据流；重新编码时音频同样直接复制（`-c:a copy`），不做二次压缩。

划重点：

- 去结尾（`-t`）依赖 `ffprobe` 读到的时长；缺少 `ffprobe.exe` 时只去掉开头的任务仍可正常运行。
- 流复制在封装层按时间戳丢弃数据包，实际起播画面与关键帧位置、播放器解码策略有关，可能出现开头短暂花屏或起点偏差；需要严格卡点时请使用重新编码。
- 重编码音频为直接复制，若源音频编码与目标容器不兼容（极少见），可先用其它工具单独处理音频。

---

## 项目结构

```text
FFGUI/
├── ffgui.py            # 全部程序逻辑（界面 + 调用 ffmpeg）
├── logo.ico            # 窗口 / exe 图标
├── requirements.txt    # 可选依赖（拖拽）
├── docs/
│   ├── hero.png        # 项目主图
│   └── screenshot.png  # 界面截图
├── LICENSE             # MIT 许可证
└── ffmpeg/             # 自行放置的 FFmpeg 二进制（已被 .gitignore 忽略）
    └── bin/
        ├── ffmpeg.exe
        ├── ffprobe.exe
        └── *.dll
```

`ffgui.py` 内部按职责分为：参数解析（`parse_time` / `fmt_secs`）、工具查找（`find_tool`）、界面构建（`App._build_ui`）、
后台工作线程（`App._worker`）与 ffmpeg 进程封装（`App._run_ffmpeg`）。核心处理的 ffmpeg 命令大致如下：

```text
# 流复制
ffmpeg -y -hide_banner -nostats -loglevel error -progress pipe:1 -i INPUT \
       -ss START -t REMAIN -map 0 -dn -c copy OUTPUT

# 重新编码
ffmpeg -y -hide_banner -nostats -loglevel error -progress pipe:1 \
       -ss START -i INPUT -t REMAIN -map 0 -dn \
       -c:v libx264 -preset medium -crf 23 [-b:v 3000k] [-r 30] [-vf scale=-2:720] \
       -c:a copy OUTPUT
```

---

## 打包为 exe（可选）

```bash
pip install pyinstaller tkinterdnd2
pyinstaller -w -i logo.ico --add-data "logo.ico;." --collect-all tkinterdnd2 -n FFGUI ffgui.py
```

打包后的程序在 `dist/FFGUI/` 下，把 FFmpeg 放到 `dist/FFGUI/ffmpeg/bin/` 即可分发。
若希望从命令行启动时也能看到 ffmpeg 的错误输出，去掉 `-w` 参数即可（程序会自动附加父控制台）。

---

## 常见问题

**启动时提示「未找到 FFmpeg」**
检查 `ffmpeg\bin\ffmpeg.exe` 是否存在，或把 FFmpeg 加入 PATH。注意需要的是完整的 `bin` 目录（`ffmpeg.exe` 依赖同目录的 DLL）。

**填写了「去除结尾」却提示无法获取视频时长**
确认 `ffprobe.exe` 与 `ffmpeg.exe` 位于同一目录；或检查视频文件是否损坏、是否被其它程序占用。

**流复制剪出来的开头比填写的多了一点**
流复制的物理限制，见上文「两种模式怎么选」。请改用「重新编码」获得帧级精度。

**拖拽没反应**
先执行 `pip install tkinterdnd2` 并重启程序。未安装时仍可用「添加视频文件」按钮或右键菜单导入。

**运行 `python ffgui.py` 报 `No module named tkinter`**
当前 Python 未包含 Tkinter。请安装 python.org 官方安装包（默认勾选 tcl/tk），不要使用精简版或部分应用商店版本。

---

## 许可证

本项目基于 [MIT License](./LICENSE) 开源。

FFmpeg 是独立项目，不属于本仓库的一部分，其二进制分发与使用需遵循 FFmpeg 自身的许可证（LGPL / GPL，取决于构建选项）。
