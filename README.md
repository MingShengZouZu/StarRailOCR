<div align="center">

<img src="web/assets/app.svg" width="88" height="88" alt="StarRailOCR Logo" />

# StarRailOCR（星穹背包与开拓力识别）

**《崩坏：星穹铁道》全自动离线背包养成材料与开拓力 / 燃料识别工具**

[![Release](https://img.shields.io/github/v/release/MingShengZouZu/StarRailOCR?style=flat-square&color=e4c378)](https://github.com/MingShengZouZu/StarRailOCR/releases/latest)
[![Platform](https://img.shields.io/badge/Platform-Windows%2010%2F11-6ea8fe?style=flat-square)](https://github.com/MingShengZouZu/StarRailOCR/releases)
[![Python](https://img.shields.io/badge/Python-3.10%2B-34d399?style=flat-square)](https://www.python.org/)
[![License](https://img.shields.io/github/license/MingShengZouZu/StarRailOCR?style=flat-square&color=e4c378)](LICENSE)

【StarRailHub 生态】零点击极速扫描 · 100% 本地离线 · 支持独立运行与 StarRailToolbox 多标签内嵌

[下载最新版](https://github.com/MingShengZouZu/StarRailOCR/releases/latest) · [生态全家桶](#starrailhub-生态全家桶) · [快速开始](#快速开始) · [开发与打包](#开发测试与打包)

</div>

---

## 视觉预览

<div align="center">
  <img src="docs/screenshots/main.png" width="49%" alt="StarRailOCR 主界面" />
  <img src="docs/screenshots/settings.png" width="49%" alt="StarRailOCR 设置弹窗" />
</div>

- 遵循 **StarRailHub Design System v1（星穹黑金智库）** 统一暗色视觉语言，支持独立无边框窗口（`46px` 紧凑顶栏）与 `StarRailToolbox` 多标签内嵌态（`--no-gui` + `?embedded=1`）。
- 扫描时在屏幕顶部居中弹出大号防误触穿透横幅（始终置顶 + 鼠标穿透 + 不抢焦点 + `WDA_EXCLUDEFROMCAPTURE` 截屏隐身），肉眼醒目提示勿动键鼠且 100% 不干扰 OCR 截图。

---

## StarRailHub 生态全家桶

本仓库是 `StarRailHub` 全生态的平等独立模块，遵循统一架构与共享数据契约 [CONTRACT.md（v2.3）](https://github.com/MingShengZouZu/StarRailCore/blob/main/docs/CONTRACT.md)（本仓只读镜像：[docs/CONTRACT.md](docs/CONTRACT.md)）：

| 生态模块 | 定位与职责 | 默认端口 |
|---|---|---|
| [StarRailCore](https://github.com/MingShengZouZu/StarRailCore) | 0 号纯数据底库与三层按需分包源（契约唯一上游） | — |
| [StarRailToolbox](https://github.com/MingShengZouZu/StarRailToolbox) | 可选模块管家、多源下载器与多标签内嵌工作台 | `127.0.0.1:8730` |
| [StarRailMagicData](https://github.com/MingShengZouZu/StarRailMagicData) | 纯视觉图鉴与游戏数据观察前端 | `127.0.0.1:8731` |
| [StarRailCalc](https://github.com/MingShengZouZu/StarRailCalc) | 独立角色/光锥养成计算与刷取规划工作台 | `127.0.0.1:8732` |
| **[StarRailOCR](https://github.com/MingShengZouZu/StarRailOCR)** | **零点击离线背包材料与开拓力/燃料识别工具（本仓库）** | **`127.0.0.1:8733`** |
| StarRailRunner（即将公开） | 自动化刷本执行器前端 | `127.0.0.1:8734` |

---

## 核心功能与边界

- **零点击极速扫描背包（100% 离线）**：基于稀有度分桶的多尺度 Masked-NCC 图标匹配 + `RapidOCR` 批量数字识别，内置 **148 种**养成材料词典与精简 `64×64` 图标库（总计仅 ~362 KB），**无需强依赖 `StarRailCore` 即可单装独立运行**（检测到 `<dataRoot>/data/data.json` 时自动增量合并最新材料词典）。
- **开拓力 / 后备开拓力 / 燃料 / 星琼识别**：自动读取地图与「开拓力补充」弹窗数据并换算可用总开拓力（上限 300），识别完毕按 `Esc` 退出，绝不点击任何确认按钮。
- **多分辨率 16:9 适配与随时停止**：启用 Windows `Per-Monitor DPI Awareness V2`，已验证 **720p / 1080p / 2K / 4K**；随时按 **`F8`** 或 **`F12`** 立即停止，扫完自动切回原窗口。
- **前向无损共享存档与多工具实时联动**：原子写入 `<dataRoot>/user/inventory.json`（递增 `rev`，保留未知顶层域与扩展字段），自动发现 `services.json` 中在线的 `StarRailMagicData` / `StarRailCalc` 并绕过系统代理直接回环推送；运行日志统一落盘至 `<dataRoot>/logs/ocr.log`。
- **明确边界**：仅负责纯本地离线图像识别与常规键鼠输入模拟，**不内置视觉图鉴/养成计算逻辑，不读取或修改任何游戏内存与客户端文件，不联网上传账号数据**。

---

## 快速开始

### 方式一：通过 StarRailToolbox 一键安装（推荐）
在 `StarRailToolbox` 的模块商店中选择 **StarRailOCR** 即可一键下载校验（`.sha256`）、增量更新，并在 Toolbox 多标签页内直接打开或弹出独立窗口。

### 方式二：独立下载绿色版
1. 前往 [Releases](https://github.com/MingShengZouZu/StarRailOCR/releases/latest) 下载完整绿色版 **`StarRailOCR-x.x.x-release.zip`**（解压即用，无需 Python 环境）。
2. 解压后双击 **`StarRailOCR.exe`**（自动以管理员权限启动，以便正常读取与操作游戏窗口）。
3. 首次启动按弹窗引导选择共享数据目录 `<dataRoot>`（如 `D:\StarRailHubData`，仅需配置一次，平时可在右上角 `⚙` 修改）。
4. 打开《崩坏：星穹铁道》（16:9 窗口或全屏，停留在主界面或背包），点击 **「一键开始扫描」** 即可。

> **增量升级**：已有完整版的用户后续只需下载 **`StarRailOCR-x.x.x-app-patch.zip`**（约 ~500 KB）覆盖解压，不会影响本地存档与配置。

---

## 开发、测试与打包

```text
StarRailOCR/
├── ocr_app.py                 # 独立桌面入口（pywebview + 本地 HTTP + --no-gui 内嵌支持）
├── run_pipeline.py            # 五步解耦流水线总调度器
├── module.json                # StarRailToolbox 模块清单（v2）
├── web/                       # Design System v1 前端界面与统一图标
├── starrail_ocr/              # 核心识别库、轻 Hub 协议与穿透式提醒横幅
├── scripts/                   # 独立步骤脚本、图标生成与双包 PyInstaller 打包脚本
├── data/                      # 内置 148 种养成材料词典与精简图标库
├── docs/                      # CONTRACT.md（只读镜像）
└── tests/                     # 单元测试（背包 / 体力 / 多分辨率 / 轻 Hub / 安全基线）
```

```powershell
# 安装依赖并启动桌面端（或 --no-gui 纯服务模式）
pip install -r requirements.txt
python ocr_app.py
python ocr_app.py --no-gui --port 8733

# 命令行运行五步流水线（支持 --skip-enter / --skip-stamina / --stamina-only）
python run_pipeline.py --mode fast

# 运行全套单元测试
python -m pytest -q

# 构建秒开 --onedir 与双发版压缩包 + .sha256 校验文件
pip install pyinstaller
python scripts/build_exe.py --release-zips
```

---

## 免责与开源协议

- 《崩坏：星穹铁道》游戏美术素材、道具图标与文本版权均归属 **米哈游（HoYoverse / miHoYo）**，本项目仅作非商业个人养成辅助与学习交流工具。
- 识别引擎基于开源项目 [RapidOCR](https://github.com/RapidAI/RapidOCR) 与 [OpenCV](https://opencv.org/)。
- 本项目基于 [MIT License](LICENSE) 开源。
