# StarRailHub 生态架构与共享数据规范（v1.0）

> 本文档定义 `StarRailHub` 全生态（`StarRail-Toolbox`、`StarRail-MagicData`、`StarRail-Calc` 及未来任意独立模块）的**模块化边界、轻 Core 机制、用户自选数据目录规范与跨应用接口契约**。可直接同步至各独立仓库作为统一开发基准。

---

## 1. 生态定位与职责边界（彻底单向解耦）

```text
             ┌─────────────────────────────┐
             │      StarRail-Toolbox       │  ← 唯一模块管家（可选安装）
             │   注册表 / 商店 / 下载 / 更新  │    负责安装、卸载、更新、统一启动
             │         卸载 / 统一启动       │
             └────────┬───────────┬────────┘
                      │ 管理/拉起  │ 管理/拉起
                      ▼           ▼
     ┌───────────────────┐     ┌───────────────────┐
     │ StarRail-MagicData│     │   StarRail-Calc   │  ← 平等的独立子应用
     │  纯数据中枢+视觉图鉴 │     │   独立养成计算器   │    (及 OCR / 未来模块)
     └─────────┬─────────┘     └─────────┬─────────┘
               │                         │
               └──────────┬──────────────┘
                          ▼
       ┌───────────────────────────────────────┐
       │   StarRailHub Core（轻库 + 共享目录）   │
       │  bootstrap.json → <用户自选 dataRoot>  │
       └───────────────────────────────────────┘
```

### 核心原则
1. **无强制中心宿主**：`StarRail-Toolbox`、`StarRail-MagicData`、`StarRail-Calc` 及未来新模块**全部是平等的独立应用**。用户哪怕只下载其中任意 1 个或 2 个模块，也必须能**100% 独立启动和使用**。
2. **MagicData 不再管模块**：`StarRail-MagicData` 彻底剥离模块注册表、下载安装、卸载、模块中心 UI 及特定子应用跳转入口，专注作为**权威离线数据构建/更新源 + 视觉图鉴展示端**。
3. **Toolbox 接管全部模块治理**：原验证成熟的模块管理思想（声明式 `modules.json` 注册表、多镜像源回退下载、本地 ZIP 导入、`.git` 开发仓库防覆盖/误删保护、版本比对、独立进程拉起）整体归属 `StarRail-Toolbox`。
4. **Core 极轻化（类 MAAFramework 依赖库模式）**：不要求用户单独安装一个 `Core.exe`；`starrail-core` 作为极轻的共享库/规范被各模块直接内置，配合本机共享数据目录实现零配置互通。

---

## 2. 统一数据与缓存目录规范（借鉴胡桃工具箱）

### 2.1 C 盘“门牌号”指针文件（唯一固定路径）
所有模块启动时，按以下固定优先级定位生态总数据目录 `<dataRoot>`：

1. **环境变量**：`STARRAIL_HUB_HOME`（若存在且非空，最高优先级，便于开发/测试隔离）
2. **门牌号指针文件**：`%LOCALAPPDATA%\StarRailHub\bootstrap.json`
   ```json
   {
     "schema": "starrail-hub-bootstrap-v1",
     "dataRoot": "D:\\StarRailHubData"
   }
   ```
3. **便携回退（可选）**：若未配置 `bootstrap.json`，启动首次引导界面让用户选择目录；引导默认建议非 C 盘目录或文档目录，确认后写入 `bootstrap.json`。

> **设计收益**：
> - 无论用户把 `MagicData`、`Calc`、`Toolbox` 各自解压在哪个盘或文件夹，所有模块只需读取这一个 ~100 字节的 `bootstrap.json`，即可瞬间共享同一份数据与存档。
> - **首次引导全局只弹一次**：谁先启动谁引导，后续再下载其他任何模块直接静默读取 `bootstrap.json`，不再重复询问。
> - **不污染 C 盘**：99.9% 的体积（立绘缓存、WebView2 缓存、用户存档、日志）全部落在用户自选的 `<dataRoot>` 中；C 盘仅保留 `bootstrap.json`（~100 B）与必要时的 `pythonnet_rt`（~500 KB，仅程序路径含中文时生成）。

### 2.2 `<dataRoot>` 内部标准目录树
```text
<dataRoot>/                          # 例如 D:\StarRailHubData
├── data/                            # 共享游戏基础数据（静态只读为主，由 MagicData 或自动拉取更新）
│   ├── data.json                    # 全量角色/光锥/材料/遗器/行迹/配装/曲线
│   └── assets/                      # 共享本地化图标与立绘素材
├── user/                            # 共享用户动态存档（独立于任何模块本体，卸载重装不丢数据）
│   ├── inventory.json               # 背包材料库存 + 体力（Calc / OCR / 未来模块共享）
│   ├── owned.json                   # 已拥有角色与练度配置
│   └── settings.json                # 生态级偏好设置
├── cache/                           # 各模块独立运行缓存（互不锁文件）
│   ├── magicdata/                   # MagicData 的 WebView2 profile
│   ├── calc/                        # Calc 的 WebView2 profile
│   └── toolbox/                     # Toolbox 的 WebView2 profile
├── logs/                            # 统一运行与崩溃日志
│   ├── magicdata.log
│   ├── calc.log
│   └── toolbox.log
└── services.json                    # 运行时服务发现表（记录活跃模块端口/PID/版本）
```

> 若通过 `StarRail-Toolbox` 下载安装模块，模块程序本体可默认存放在 `<dataRoot>/apps/<dirName>/`（或由用户在 Toolbox 中自定义安装根目录）。

---

## 3. 轻 Core（`starrail-core`）规范

`starrail-core` 是各模块共同遵循的轻量公共能力层（Python 项目可直接依赖 `starrail_data` 演进包，其他语言按同样 JSON Schema 实现），严禁塞入重型业务依赖（如 OCR 推理引擎、UI 框架）。

### 3.1 必须包含的 4 项基础能力
1. **目录定位器（Bootstrap Resolver）**
   - 读取 `STARRAIL_HUB_HOME` → `%LOCALAPPDATA%\StarRailHub\bootstrap.json`。
   - 提供 `get_data_root()`、`get_user_dir()`、`get_cache_dir(app_id)`、`get_log_path(app_id)`。
2. **多级兜底数据加载链（保障单模块 100% 独立可用）**
   任意业务模块（如 `Calc`）读取游戏核心数据 `data.json` 时按以下优先级：
   1. 本机运行中的 `MagicData` HTTP 服务（查 `services.json`）
   2. 共享目录 `<dataRoot>/data/data.json`
   3. 同级目录 `../StarRail-MagicData/web/data.json`（兼容旧开发布局）
   4. 模块自带的兜底 `data.json`（或一键从远端拉取最新 `data.json` 写入 `<dataRoot>/data/data.json`）
3. **共享用户存档读写（带乐观锁版本号 `rev`）**
   - `inventory.json` 统一结构：
     ```json
     {
       "schema": "starrail-inventory-v1",
       "rev": 12,
       "updatedAt": "2026-11-28T08:00:00Z",
       "source": "calc",
       "items": { "110111": 45 },
       "stamina": { "current": 180, "max": 240, "reserve": 1200 }
     }
     ```
   - 写入采用“写临时文件 + 原子 `os.replace`”，避免多模块并发读写损坏文件。
4. **运行时服务发现（`services.json`）**
   - 模块启动本地 HTTP 服务后，将自身注册到 `<dataRoot>/services.json`，退出时注销；读取方须校检 PID 存活或 `/api/status` 探活：
     ```json
     {
       "magicdata": { "url": "http://127.0.0.1:8731", "pid": 12345, "version": "1.4.0" },
       "calc": { "url": "http://127.0.0.1:8732", "pid": 23456, "version": "1.1.1" }
     }
     ```

### 3.2 Windows 桌面打包公共底座（经验沉淀）
所有使用 `PyInstaller + pywebview` 的独立模块统一遵循：
1. **打包模式**：优先 `--onedir`（零解压秒开），配合同级 `<exe>.config` 开启 `<loadFromRemoteSources enabled="true"/>`，防止低完整性目录或浏览器下载解压后的 `Zone.Identifier` 触发 `.NET 0x80131515` 异常。
2. **中文路径兼容**：初始化 `pywebview` 前将 `pythonnet/runtime` 镜像至纯 ASCII 路径（`%LOCALAPPDATA%\StarRailHub\pythonnet_rt`）。
3. **统一提权策略（`--uac-admin`）**：桌面版打包统一启用 `--uac-admin`，既避免盘根目录新建共享目录与低完整性目录写入被权限拦截，也与需要游戏截图/OCR 权限的 `Calc` 保持一致；由管理员权限的 `StarRail-Toolbox` 拉起各子模块时自动继承权限，全程仅需一次 UAC 确认。

---

## 4. `StarRail-MagicData` 对外稳定数据契约

解耦后，`StarRail-MagicData` 默认监听 `http://127.0.0.1:8731`，仅暴露与**数据与图鉴**相关的稳定端点（不再包含任何 `/api/modules*` 路由）：

| 端点 | 方法 | 用途 |
|---|---|---|
| `/data.json` | `GET` | 全量游戏核心数据（带 `ETag`） |
| `/assets/*` | `GET` | 本地化图标与角色立绘素材（`ETag` + `Cache-Control: max-age=604800`） |
| `/api/status` | `GET` | 服务存活探针、软件版本与数据元信息 |
| `/api/inventory` | `GET` / `POST` | 共享背包材料与体力读写接口 |
| `/api/inventory/clear` | `POST` | 清空共享库存 |
| `/api/update*` | `GET` / `POST` | 游戏数据拉取更新与进度查询 |
| `/api/app/*` | `GET` / `POST` | MagicData 本体版本检查、更新与回滚 |

---

## 5. `StarRail-Toolbox` 模块注册表规范（原 MagicData 思想迁移）

原 `config/modules.json` 与 `scripts/modules_mgr.py` 的设计整体移交 `StarRail-Toolbox`，推荐注册表结构：

```json
{
  "schema": "starrail-modules-registry-v1",
  "modules": [
    {
      "id": "magicdata",
      "dirName": "StarRail-MagicData",
      "name": "StarRail MagicData（数据中枢与图鉴）",
      "repo": "MingShengZouZu/StarRail-MagicData",
      "type": "standalone-app",
      "assetPattern": "StarRailData-*-release.zip",
      "patchPattern": "StarRailData-*-app-patch.zip",
      "mirrors": ["https://ghfast.top/", "https://ghproxy.net/", ""]
    },
    {
      "id": "calc",
      "dirName": "StarRail-Calc",
      "name": "StarRail Calc（养成计算器）",
      "repo": "MingShengZouZu/StarRail-Calc",
      "type": "standalone-app",
      "requires": ["core-data"],
      "optional": ["inventory.scan", "stamina.scan"],
      "assetPattern": "StarRail-Calc-*-release.zip",
      "patchPattern": "StarRail-Calc-*-app-patch.zip",
      "mirrors": ["https://ghfast.top/", "https://ghproxy.net/", ""]
    }
  ]
}
```

**关键保护规则（Toolbox 必须保留）**：
- 安装/覆盖/卸载目标目录前，若检测到目录内存在 `.git`（开发态源码仓库），**必须拒绝操作并返回明确提示**，防止误覆盖或误删开发者本地仓库。
- 所有模块采用独立进程拉起（`subprocess.Popen`），严禁互相嵌入 DOM 或共享同一 WebView2 进程。

---

## 6. 发版资产规范（双包齐发）

生态内所有桌面应用仓库发布正式 GitHub Release（如 `v1.4.0`）时，**必须同时构建并上传两类压缩包**，避免新用户或 `StarRail-Toolbox` 只能下到缺运行时的补丁包：

1. **完整绿色发行包（`*-<ver>-release.zip`）**
   - 面向**新用户**与 **`StarRail-Toolbox` 首次安装**。
   - 必须包含完整的 `--onedir` 运行产物（`<App>.exe`、`_internal/`、`<App>.exe.config`）以及开箱即用所需的本地静态资源与初始数据。
2. **轻量增量补丁包（`*-<ver>-app-patch.zip`）**
   - 面向**老用户软件内一键升级**（或 Toolbox 增量更新）。
   - 仅包含源码/前端/脚本等轻量程序本体文件（通常 < 1 MB），覆盖升级时绝不覆盖用户本地数据、存档与已缓存的立绘素材。

> **小补丁例外**：仅当明确发布极小热修且不涉及 EXE/运行时变动时，仍建议尽量同时补齐完整包，以保证 GitHub Release 的 `Latest` 标签下始终可被新用户与 Toolbox 直接安装。
