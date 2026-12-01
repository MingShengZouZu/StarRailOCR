<div align="center">

<img src="web/assets/app.svg" width="88" height="88" alt="StarRail-OCR Logo" />

# StarRailOCR

**《崩坏：星穹铁道》全自动离线背包养成材料 & 开拓力 / 燃料识别工具**

[![Release](https://img.shields.io/github/v/release/MingShengZouZu/StarRailOCR?style=flat-square&color=8b7bff)](https://github.com/MingShengZouZu/StarRailOCR/releases/latest)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-2b7de9?style=flat-square)](https://github.com/MingShengZouZu/StarRailOCR/releases)
[![Python](https://img.shields.io/badge/Python-3.10%2B-f2c97d?style=flat-square)](https://www.python.org/)
[![License](https://img.shields.io/github/license/MingShengZouZu/StarRailOCR?style=flat-square&color=4ad295)](LICENSE)

独立绿色桌面程序 · 100% 本地离线识别 · StarRailHub 生态共享存档

[下载最新版](https://github.com/MingShengZouZu/StarRailOCR/releases/latest) · [快速上手](#快速上手普通玩家) · [生态联动](#starrailhub-生态联动) · [命令行与开发](#开发者与命令行用法)

</div>

---

## 核心特性

- **开箱即用的独立桌面界面**：采用与 `StarRailHub` 工具家族统一的深空暗色主题（`pywebview` 无边框窗口），提供清晰的 3 步使用引导、模式切换（背包 + 体力 / 仅背包材料 / 仅体力燃料）、5 步实时进度条与最近扫描结果摘要，无需安装 Python。
- **扫描期间防误触大号悬浮提示**：扫描时在屏幕顶部居中显示高对比度穿透式横幅，具备**始终置顶 + 鼠标穿透 + 不抢焦点 + 截屏隐身（`WDA_EXCLUDEFROMCAPTURE`）**，肉眼清晰提醒勿动键鼠且 100% 不干扰 OCR 截图识别。
- **零点击极速扫描背包（100% 离线）**：基于稀有度分桶的多尺度 Masked-NCC 图标匹配 + `RapidOCR` 批量数字识别，无需逐格点击；内置 **148 种**养成材料词典与精简 `64×64` 图标库（总计仅 ~362 KB）。
- **开拓力 / 后备开拓力 / 燃料 / 星琼识别**：自动读取地图与「开拓力补充」弹窗中的当前开拓力、后备开拓力、燃料数量与星琼并换算总可用开拓力，识别完成后按 `Esc` 安全退出（绝不点击「确认」）。
- **多分辨率 16:9 适配**：自动启用 Windows `Per-Monitor DPI Awareness V2`，已在 **720p / 1080p / 2K / 4K**（含系统 DPI 缩放）下验证通过。
- **随时安全停止**：扫描过程中随时按下 **`F8`** 或 **`F12`** 即可立即停止，结束后自动切回扫描前的窗口。
- **StarRailHub v1.0 生态互通**：内置轻 Core，扫描结果自动原子写入共享目录 `<dataRoot>/user/inventory.json`（乐观锁 `rev` 递增），并自动发现运行中的 `StarRail-MagicData` 与 `StarRail-Calc` 实时推送。

---

## 快速上手（普通玩家）

1. 前往 [Releases](https://github.com/MingShengZouZu/StarRailOCR/releases/latest) 下载完整绿色版 **`StarRail-OCR-x.x.x-release.zip`**（解压即用，内置全部运行环境与离线 OCR 模型）。
2. 解压到任意目录，直接双击 **`StarRail-OCR.exe`**（程序会自动请求管理员权限，以正常读取和控制游戏窗口）。
3. 首次启动若未配置过生态共享目录，按弹窗引导选择一个目录（建议非 C 盘），之后随时可点击右上角 `⚙` 修改。
4. 打开《崩坏：星穹铁道》（16:9 窗口或全屏，停留在主界面或背包页面），在工具中点击 **「一键开始扫描」**：
   - 扫描期间请勿移动鼠标或触碰键盘；
   - 如需中途停止，随时按 **`F8`** 或 **`F12`**；
   - 完成后自动切回窗口展示结果，并自动同步至 `StarRail-MagicData` / `StarRail-Calc`。

> **更新说明**：已有完整版的用户后续只需下载体积约 ~500 KB 的 **`StarRail-OCR-x.x.x-app-patch.zip`** 覆盖解压，或通过 `StarRail-Toolbox` 一键增量更新，不会覆盖任何本地数据。

---

## StarRailHub 生态联动

本工具遵循 [StarRailHub 生态架构与共享数据规范（v1.0）](docs/ECOSYSTEM-SPEC.md)，可完全独立运行，也可与家族其他工具无缝协作：

| 生态模块 | 定位 | 联动方式 |
|---|---|---|
| [StarRail-Toolbox](https://github.com/MingShengZouZu/StarRail-Toolbox) | 统一模块商店、多源下载与启动台 | 一键安装、增量更新与独立拉起本工具 |
| [StarRail-MagicData](https://github.com/MingShengZouZu/StarRail-MagicData) | 离线视觉图鉴与权威数据中枢 | 共享 `<dataRoot>/data/data.json` 材料底库，实时接收 `POST /api/inventory` |
| [StarRail-Calc](https://github.com/MingShengZouZu/StarRail-Calc) | 独立角色/光锥养成计算器 | 共享 `<dataRoot>/user/inventory.json` 背包材料与可用开拓力，支持实时推送 |
| **StarRailOCR**（本仓库） | 离线背包材料与体力扫描器 | 产出共享库存与体力数据，驱动计算器精准规划刷取体力 |

### 共享目录约定
通过 `%LOCALAPPDATA%\StarRailHub\bootstrap.json`（或环境变量 `STARRAIL_HUB_HOME`）定位 `<dataRoot>`：
- `<dataRoot>/user/inventory.json`：共享背包库存与体力存档（原子写入 + `rev` 乐观锁，体力同时兼容 `power/powerMax/reservedPower` 与 `current/max/reserve`）
- `<dataRoot>/data/data.json`：优先读取的共享材料词典（无共享目录时自动回退内置词典）
- `<dataRoot>/services.json`：运行时服务发现（自动识别在线的 `MagicData` / `Calc` 端口）
- `<dataRoot>/cache/ocr/`：独立 WebView2 界面缓存
- `<dataRoot>/logs/ocr.log`：统一运行日志

详细 HTTP 协议与数据结构可查阅 [integration/magicdata_patch_guide.md](integration/magicdata_patch_guide.md)。

---

## 开发者与命令行用法

### 1. 安装依赖并启动桌面端

```powershell
pip install -r requirements.txt
python ocr_app.py
```

支持无界面调试模式（仅启动本地 HTTP 服务，默认端口 `8733`）：

```powershell
python ocr_app.py --no-gui --port 8733
```

### 2. 命令行五步独立流水线

`run_pipeline.py` 以独立子进程依次执行 5 个解耦步骤，可单独调用或组合运行：

```powershell
# 完整扫描（进背包 -> 扫材料 -> 扫体力 -> 同步 -> 恢复窗口）
python run_pipeline.py --mode fast

# 跳过自动进背包（游戏已在背包「养成材料」顶部）
python run_pipeline.py --skip-enter

# 仅扫描背包材料（跳过体力）
python run_pipeline.py --skip-stamina

# 仅扫描开拓力与燃料（保留已有背包材料）
python run_pipeline.py --stamina-only

# 单独运行各子步骤
python scripts/step2b_scan_stamina.py
python scripts/step3_sync_magicdata.py

# 备用逐格点击模式（不依赖图标库）
scan_click.bat
```

### 3. 坐标校准、离线测试与单元测试

```powershell
# 运行全套单元测试
python -m pytest -q

# 生成网格坐标校准预览图 output/calibration_preview.png
python -m starrail_ocr calibrate

# 离线测试单张背包截图 / 体力截图
python -m starrail_ocr test-page -i bag.png
python scripts/step2b_scan_stamina.py --image-map map.jpg --image-popup popup.jpg

# 新增图标后精简为 64×64 RGBA 优化 PNG
python scripts/optimize_icons.py
```

### 4. 构建 Windows 秒开版与双发版压缩包

```powershell
pip install pyinstaller
python scripts/build_exe.py --release-zips
```

构建完成后自动输出：
- 根目录秒开运行版：`StarRail-OCR.exe` + `StarRail-OCR.exe.config` + `_internal/`
- `dist/StarRail-OCR-<version>-release.zip`（完整绿色发行包）
- `dist/StarRail-OCR-<version>-app-patch.zip`（轻量增量补丁包）

---

## 项目结构

```text
StarRailOCR/
├── ocr_app.py                 # 独立桌面引导程序入口（pywebview + 本地 HTTP + 冻结态分发）
├── run_pipeline.py            # 五步解耦流水线总调度器
├── module.json                # StarRail-Toolbox 模块清单
├── web/                       # 桌面引导界面（HTML / CSS / JS / 星穹图标）
├── starrail_ocr/              # 核心识别库
│   ├── scanner.py             # 零点击背包网格扫描与翻页引擎
│   ├── icon_matcher.py        # 稀有度分桶 + 多尺度 Masked-NCC 图标匹配
│   ├── ocr_engine.py          # RapidOCR 离线数字与文本识别封装
│   ├── catalog.py             # 材料词典加载与模糊匹配
│   ├── window.py              # Win32 窗口管理、DPI 适配、截图与急停监听
│   ├── overlay.py             # Win32 截屏隐身穿透式顶部防误触横幅
│   ├── hub_core.py            # StarRailHub v1.0 轻 Core（bootstrap / 原子存档 / 服务发现）
│   └── sync_client.py         # 共享存档写入与本地服务自动推送
├── scripts/                   # 独立步骤脚本、图标优化与 PyInstaller 打包脚本
├── data/                      # 内置 148 种养成材料词典与精简图标库
├── docs/                      # 生态规范文档（ECOSYSTEM-SPEC.md）
├── integration/               # 接口对接文档
└── tests/                     # 单元测试（背包 / 体力 / 多分辨率 / 轻 Core / 桌面服务）
```

---

## 安全与免责声明

- 本工具为**纯本地离线图像识别与常规键鼠输入模拟**，不读取、不修改任何游戏内存或客户端文件，不联网上传任何账号数据。
- 扫描体力时仅读取弹窗数字后按 `Esc` 退出，绝不点击任何消耗星琼或燃料的确认按钮。
- 本项目基于 [MIT License](LICENSE) 开源，仅供个人养成规划与学习交流使用。
