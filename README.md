# StarRailOCR

《崩坏：星穹铁道》全自动离线背包材料 + 开拓力/燃料 OCR 识别工具，专为 [StarRail-MagicData](https://github.com/MingShengZouZu/StarRail-MagicData) 养成计算器提供「已有材料 + 可用体力」一键自动回填。

## 核心特性
- **五步解耦独立流水线**：由 [run_pipeline.py](run_pipeline.py) 按顺序以独立子进程执行，启动、背包识别、体力识别、回填同步、收尾恢复完全隔离，互不干扰。
- **零点击极速扫背包（100% 离线）**：基于稀有度分桶的多尺度 Masked-NCC 图标匹配 + 批量纯 rec 数字识别，不点击格子，内置 **148 种**养成材料词典与精简 `64×64` 图标库（总计仅 ~362 KB）。
- **独立开拓力与燃料识别**：自动退回大世界 → `M` 键打开地图 → 点击 `+` 打开「开拓力补充」弹窗 → 读取当前开拓力、后备开拓力、燃料与星琼并换算总可用体力 → `Esc` 安全退出（绝不点击「确认」）。
- **多分辨率 16:9 适配**：自动启用 Windows `Per-Monitor DPI Awareness V2`，已在 **720p / 1080p / 2K / 4K**（含系统缩放与夜间护眼模式）下验证通过。
- **安全急停与窗口恢复**：全程随时按 **`F8`** 或 **`F12`** 立即中止；扫完自动将原命令行窗口切回前台。

## 安装依赖

```powershell
pip install -r requirements.txt
```

## 快速上手

### 方式一：一键全自动（推荐）
直接双击根目录的 `scan.bat`（自动请求管理员权限以控制游戏窗口）：

1. `[1/5]` 自动发现并启动 `StarRail.exe` → 自动进入游戏 → 打开背包「养成材料」页并归顶
2. `[2/5]` 零点击极速扫描全部养成材料与信用点 → 保存 `output/inventory.json`
3. `[3/5]` 独立扫描当前开拓力、后备开拓力与燃料 → 保存 `output/stamina.json`
4. `[4/5]` 自动推送库存与体力至 `http://127.0.0.1:8731/api/inventory`（StarRail-MagicData）
5. `[5/5]` 自动将原窗口切回前台（可选 `--close-game` 扫完关闭游戏）

### 方式二：命令行分步 / 按需运行

```powershell
# 运行完整 5 步流水线
python run_pipeline.py --mode fast

# 跳过自动启动/进背包（游戏已在背包「养成材料」顶部）
python run_pipeline.py --skip-enter

# 仅扫背包，跳过体力扫描
python run_pipeline.py --skip-stamina

# 单独运行体力与燃料扫描
python scripts/step2b_scan_stamina.py

# 单独推送已扫描结果至 StarRail-MagicData
python scripts/step3_sync_magicdata.py

# 备用逐格点击模式（不依赖图标库）
scan_click.bat
```

### 坐标校准与离线测试

```powershell
# 生成校准预览图 output/calibration_preview.png
python -m starrail_ocr calibrate

# 离线测试单张背包截图
python -m starrail_ocr test-page -i path\to\bag.png

# 离线测试地图 + 体力补充弹窗截图
python scripts/step2b_scan_stamina.py --image-map map.jpg --image-popup popup.jpg
```

## 与 StarRail-MagicData 对接
- 接口协议与数据结构详见 [integration/magicdata_patch_guide.md](integration/magicdata_patch_guide.md)。
- 推送地址：`POST http://127.0.0.1:8731/api/inventory`（自动携带 `items` 与 `stamina`）。

## 开发与测试

```powershell
# 运行全套单元测试
python -m pytest -q

# 新增图标后一键精简为 64x64 优化 PNG
python scripts/optimize_icons.py
```
