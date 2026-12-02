# StarRailHub 生态架构与 StarRailCore 数据对接规范（v2.3）

> 本文档是 `StarRailHub` 全生态（`StarRailCore`、`StarRailToolbox`、`StarRailMagicData`、`StarRailCalc`、`StarRailOCR`、`StarRailRunner` 及未来任意独立模块）的**统一架构与接口契约**，合并了生态模块化治理、共享数据目录、**0 号纯数据底库 `StarRailCore` 三层分包协议**、轻 Hub 协议、安全基线、**Toolbox 多标签内嵌宿主协议**、发版规范、**统一视觉设计语言（StarRailHub Design System v1）**与**GitHub 仓库主页展示规范**。
>
> **单点维护约定（防多仓漂移）**：本规范以 **`MingShengZouZu/StarRailCore/docs/CONTRACT.md`** 为唯一上游修订源。所有跨模块契约变更均须先在 `StarRailCore` 落盘并递增版本号，其余应用仓库优先直接链接该线上地址；若需在本地保留镜像副本，须只读同步并在文档头部注明对应的基准版本，严禁在下游仓库单边分叉修改。

---

## 0. 命名总表（全生态统一无连字符 PascalCase）

全生态所有正式仓库名、默认安装目录名（`dirName`）与打包 EXE 名统一采用**无连字符 PascalCase**，彻底消除连字符混用：

| 名称 | 真正含义 | 实际出现位置 | 历史别名兼容（仅 `aliases` 过渡） |
|---|---|---|---|
| **`StarRailHub`** | **整个生态的总品牌名**（不是某个独立 EXE） | `%LOCALAPPDATA%\StarRailHub\bootstrap.json`、`STARRAIL_HUB_HOME`、生态文档 | — |
| **`<dataRoot>`**（默认建议名 `StarRailHubData`） | **用户自选的本机共享总目录**（含 `data/`、`user/`、`cache/`、`logs/`、`apps/`） | `bootstrap.json` 中的 `dataRoot` 字段（如 `D:\StarRailHubData`） | 代码中一律读取 `<dataRoot>`，绝不硬编码目录名 |
| **`StarRailCore`** | **0 号纯数据底库**（纯数据与分包素材仓，无前端/EXE） | 仓库 `MingShengZouZu/StarRailCore`、Release 三层包、`schema: "starrail-core-v1"`，落盘至 `<dataRoot>/data/` | 取代旧规划名 `StarRail-DataHub` |
| **`StarRailToolbox`** | **可选模块管家与多标签工作台** | 仓库 `MingShengZouZu/StarRailToolbox`、`id: "toolbox"`、`StarRailToolbox.exe` | `StarRail-Toolbox`、`StarRail-ToolBox` |
| **`StarRailMagicData`** | **纯视觉图鉴观察前端**（零内置数据/零计算） | 仓库 `MingShengZouZu/StarRailMagicData`、`id: "magicdata"`、`StarRailMagicData.exe` | `StarRail-MagicData`、`StarRail MagicData`、旧包前缀 `StarRailData` |
| **`StarRailCalc`** | **独立养成计算与刷取规划工作台** | 仓库 `MingShengZouZu/StarRailCalc`、`id: "calc"`、`StarRailCalc.exe` | `StarRail-Calc` |
| **`StarRailOCR`** | **独立背包材料与开拓力 OCR 工具** | 仓库 `MingShengZouZu/StarRailOCR`、`id: "ocr"`、`StarRailOCR.exe` | `StarRail-OCR` |
| **`StarRailRunner`** | **独立自动化执行器前端**（驱动外部小助手刷本） | 仓库 `MingShengZouZu/StarRailRunner`、`id: "runner"`、`StarRailRunner.exe` | `StarRail-Runner` |
| **`StarRailData` / `starrail_data`** | **历史旧名**（拆分前 MagicData 旧包前缀与内部 `hub.py` 目录） | 仅兼容老版本过渡 | **禁止用于新模块/新接口/新文档** |

> **一句话记忆**：品牌叫 **`StarRailHub`**，用户共享根目录叫 **`<dataRoot>`**，所有 6 个生态仓库统一无连字符 PascalCase（`StarRailCore`、`StarRailToolbox`、`StarRailMagicData`、`StarRailCalc`、`StarRailOCR`、`StarRailRunner`）。

---

## 1. 生态定位与职责边界（彻底单向解耦）

```text
                    ┌──────────────────────────────────────────┐
                    │             StarRailToolbox              │  ← 可选模块管家与多标签工作台（:8730）
                    │  注册表 / 商店 / 装卸 / 更新 / 多标签托管  │    调度应用与 StarRailCore 三层分包
                    └─────┬──────────┬──────────┬──────────┬───┘
                          │          │          │          │ 管理/托管
                          ▼          ▼          ▼          ▼
             ┌────────────────┐ ┌─────────┐ ┌─────────┐ ┌──────────┐
             │StarRailMagicData│ │  Calc   │ │   OCR   │ │  Runner  │ ← 平等的独立应用
             │  视觉图鉴观察   │ │养成计算 │ │背包/体力│ │ 刷本执行 │   (:8731/:8732/:8733/:8734)
             └───────┬────────┘ └────┬────┘ └────┬────┘ └────┬─────┘
                     │ 只读 data/ + 读写 user/（inventory / farm_plan）
                     └───────────────┴───────────┴───────────┘
                                     ▼
            ┌─────────────────────────────────────────────────┐
            │        <用户自选 dataRoot>（本机共享目录）         │
            │  bootstrap.json 指针 + 轻 Hub 协议（无 Core.exe） │
            │   ├── data/   ← 由 StarRailCore 三层分包落盘      │
            │   ├── user/   ← 跨模块共享存档（库存/计划/设置）   │
            │   └── cache/ logs/ services.json apps/          │
            └────────────────────────▲────────────────────────┘
                                     │ GitHub Releases（三层按需分包）
            ┌────────────────────────┴────────────────────────┐
            │     MingShengZouZu/StarRailCore（0 号纯数据底库）  │
            │  上游抓取 → 清洗构建 → 55 项校验 → 三层分包发布    │
            │    （无前端 / 无视图渲染脚本 / 无 EXE / 无计算）   │
            └─────────────────────────────────────────────────┘
```

### 核心原则
1. **0 号纯数据底库独立（`StarRailCore`）**：`MingShengZouZu/StarRailCore` 是全生态唯一的游戏数据与素材生产/分发源头，**不含任何前端界面、视图渲染 JS/CSS（如行迹图渲染脚本 `trace.js`）、GUI、EXE 或业务计算逻辑**；通过 GitHub Releases 发布三层按需分包与独立 `manifest.json`（Git 仓本身不存 77 MB+ 大图与压缩包）。
2. **视图与业务彻底下沉至各应用**：
   - **视图渲染代码与样式由各桌面应用各自内置**，以保障单模块 100% 独立运行；跨仓仅共享 `StarRailCore` 纯数据协议与文档参考 Token。
   - `StarRailMagicData` 专注视觉图鉴与数据观察；`StarRailCalc` 专注养成计算与刷取规划；`StarRailOCR` 专注背包与体力识别；`StarRailRunner` 专注外部执行器调度。
3. **无强制中心宿主**：所有桌面应用都是平等的独立应用，用户只安装其中任意 1 个模块也必须能 **100% 独立运行**。
4. **Toolbox 统一治理与可选工作台**：声明式注册表、国内多源测速下载、本地 ZIP 导入、`.git` 开发仓防误删保护、三层底库分包按需调度，以及**独立子进程隔离的多标签页内嵌托管**，全部归属 `StarRailToolbox`。
5. **轻 Hub 协议层（无 `Core.exe`）**：不需要用户安装额外常驻底座程序；路径定位、存档原子读写与服务发现由各模块内置的轻量 `hub` 协议代码（~9 KB 级别，跨语言按同一 JSON Schema 实现）完成。

### 全生态标准端口与角色分配

| 模块 ID | 仓库名 / `dirName` | 角色 | 类型 | 默认本地端口 |
|---|---|---|---|---|
| `toolbox` | `MingShengZouZu/StarRailToolbox` | 统一模块管家 / 多源下载器 / 多标签工作台 | `standalone-app` | `127.0.0.1:8730` |
| `core` | `MingShengZouZu/StarRailCore` | 0 号纯数据与分层素材底库 / 契约总源 | `data-pack` | 无（`0`） |
| `magicdata` | `MingShengZouZu/StarRailMagicData` | 纯视觉图鉴观察前端 | `standalone-app` | `127.0.0.1:8731` |
| `calc` | `MingShengZouZu/StarRailCalc` | 独立养成计算与刷取规划工作台 | `standalone-app` | `127.0.0.1:8732` |
| `ocr` | `MingShengZouZu/StarRailOCR` | 零点击背包材料与开拓力 OCR 识别工具 | `standalone-app` | `127.0.0.1:8733` |
| `runner` | `MingShengZouZu/StarRailRunner` | 自动化执行器前端（驱动外部小助手刷本） | `standalone-app` | `127.0.0.1:8734` |

---

## 2. 统一数据与缓存目录规范

### 2.1 C 盘“门牌号”指针与定位优先级
所有模块启动时，按以下固定优先级定位生态总目录 `<dataRoot>` 与底库数据目录 `<dataDir>`：

1. **环境变量 `STARRAIL_DATA_DIR`**（仅覆盖底库数据目录 `<dataDir>`，最高优先级，便于开发/测试指定底库）
2. **环境变量 `STARRAIL_HUB_HOME`**（覆盖生态总目录 `<dataRoot>`，此时 `<dataDir> = <STARRAIL_HUB_HOME>/data`）
3. **门牌号指针文件**：`%LOCALAPPDATA%\StarRailHub\bootstrap.json`
   ```json
   {
     "schema": "starrail-hub-bootstrap-v1",
     "dataRoot": "D:\\StarRailHubData"
   }
   ```
   此时 `<dataDir> = <dataRoot>/data`。
4. **首次引导（全局只弹一次）**：若未配置 `bootstrap.json`，由首个启动的模块弹出目录选择引导（默认建议非 C 盘目录），确认后写入 `bootstrap.json`；后续安装或启动其他任何模块均静默读取，不再重复询问。

> **设计收益**：无论各模块解压在哪个盘符，所有工具仅凭 ~100 字节的 `bootstrap.json` 即可零配置共享同一份底库与存档；C 盘仅留 `bootstrap.json` 与必要时的 `pythonnet_rt`（~500 KB），99.9% 体积落在用户自选盘。

### 2.2 `<dataRoot>` 内部标准目录树
```text
<dataRoot>/                          # 例如 D:\StarRailHubData
├── data/                            # 共享只读底库（由 StarRailCore 三层分包落盘）
│   ├── manifest.json                # 本机已安装分包清单（Toolbox 增量合并原子写入）
│   ├── data.json                    # [core-meta] 全量角色/光锥/材料/遗器/配装/曲线
│   ├── data.js                      # [core-meta] window.SR_DATA = {...};
│   ├── trace-data.js                # [core-meta] window.SR_TRACE = {...};
│   ├── srdata.js                    # [core-meta] UMD 无依赖只读查询 SDK
│   └── assets/
│       ├── icon/                    # [icons-common] 128×128 通用图标 PNG（含 path 64/512px）
│       ├── image/                   # [art-hd] 高清立绘/半身像/光锥卡面 WebP
│       └── bg/                      # [art-hd] starfield.png
├── user/                            # 共享用户动态存档（独立于任何应用，卸载重装不丢）
│   ├── inventory.json               # 背包材料库存 + 开拓力/燃料/星琼（Calc / OCR 共享）
│   ├── farm_plan.json               # 跨模块刷取计划清单（Calc 产出 → Runner 消费）
│   ├── owned.json                   # 已拥有角色与练度配置
│   └── settings.json                # 生态级偏好设置
├── cache/                           # 各模块独立运行缓存与本地 UI 偏好（互不锁文件）
│   ├── toolbox/
│   ├── magicdata/
│   ├── calc/
│   ├── ocr/
│   └── runner/
├── logs/                            # 统一运行与崩溃日志
│   ├── toolbox.log
│   ├── magicdata.log
│   ├── calc.log
│   ├── ocr.log
│   └── runner.log
├── services.json                    # 运行时服务发现表（活跃模块 URL/PID/版本）
└── apps/                            # （可选）Toolbox 默认模块安装根目录
    └── <dirName>/
```

---

## 3. `StarRailCore` 三层按需分包与校验协议

### 3.1 Release 资产清单（`MingShengZouZu/StarRailCore`）
每次发布 GitHub Release（Tag `v<version>`）固定产出 **7 个资产**（3 个 `.zip` + 3 个同名 `.sha256` + 1 个独立 `manifest.json`）：

| 资产名 | 分包 ID | 受众 | 包内相对路径（直接解压至 `<dataRoot>/data/`） | 体积参考 |
|---|---|---|---|---:|
| `core-meta.zip` | `core-meta` | **全生态必装**（OCR 可选） | `data.json`, `data.js`, `trace-data.js`, `srdata.js` | ~0.3 MB |
| `icons-common.zip` | `icons-common` | Calc + Runner + 图鉴列表 | `assets/icon/{character,item,light_cone,relic,skill,property,path}/**` | ~6.1 MB |
| `art-hd.zip` | `art-hd` | 仅视觉图鉴按需下载 | `assets/image/{character_portrait,character_preview,light_cone_portrait,light_cone_preview}/**`, `assets/bg/starfield.png` | ~70.6 MB |
| `manifest.json` | — | 独立 Release 资产 | 供 Toolbox 校验后**按已装分包增量合并**写入 `<dataRoot>/data/manifest.json` | ~1 KB |

> **关键约束**：
> - 三个分包的目录前缀严格互斥，任意顺序解压或单层升级都不会互相覆盖。
> - `manifest.json` **不打入 `core-meta.zip`**，从根源避免哈希循环依赖。
> - `StarRailCore` 不包含任何视图渲染脚本（如 `trace.js`）、前端 CSS 或应用私有资源（如 `app.ico`、截图）。

### 3.2 `manifest.json` 格式（`schema: "starrail-core-v1"`）
```json
{
  "schema": "starrail-core-v1",
  "version": "1.4.1",
  "gameVersion": "2026-12-01 23:43:16",
  "updatedAt": "2026-12-01T15:43:40Z",
  "packs": {
    "core-meta":    { "version": "1.4.1", "asset": "core-meta.zip",    "sha256": "<64-hex>", "size": 299232 },
    "icons-common": { "version": "1.4.1", "asset": "icons-common.zip", "sha256": "<64-hex>", "size": 6340052 },
    "art-hd":       { "version": "1.4.1", "asset": "art-hd.zip",       "sha256": "<64-hex>", "size": 74069767 }
  }
}
```
同名 `.sha256` 文件遵循 GNU `sha256sum` 格式：`<64位小写hex>  <文件名>\n`。

### 3.3 Toolbox 安装与增量更新标准流程（防部分分包误判）
1. 从 `MingShengZouZu/StarRailCore` 最新 Release 下载远端 `manifest.json` 至临时路径（**严禁直接覆盖本地**）。
2. 取当前已安装（或即将安装）模块的 `requires` 并集（以及用户勾选的可选包），得到本次目标分包集合。
3. 比对本地 `<dataRoot>/data/manifest.json` 与磁盘实际目录：仅对**本地 `packs` 中不存在**、**目标目录为空**或 **`sha256` 变更**的分包执行下载。
4. 下载完成后逐包校验 `size` 与 `sha256`；不匹配立即丢弃并报错。
5. 将校验通过的 `.zip` 解压至 `<dataRoot>/data/`。
6. **增量合并写入本地 `manifest.json`（强制）**：读取原有本地 `manifest.json`（若无则新建），更新顶层 `schema` / `version` / `gameVersion` / `updatedAt`，但 **`packs` 仅合并写入本机实际已校验并解压落盘的分包条目**，未下载的分包**绝不得**写入本地 `packs`（避免先装 Calc 后装 MagicData 时误判 `art-hd` 已存在而跳过下载）；最后通过「临时文件 + `os.replace`」原子写入 `<dataRoot>/data/manifest.json`。

### 3.4 数据文件消费格式速查
| 文件 | 导出格式 | 适用场景 |
|---|---|---|
| `data.json` | UTF-8 JSON | Python / Node / Rust / HTTP 服务直接读取 |
| `data.js` | `window.SR_DATA = {...};` | 浏览器 `<script>` 直接挂载 |
| `trace-data.js` | `window.SR_TRACE = {...};` | 浏览器动态 `<script>` 懒加载行迹树纯数据 |
| `srdata.js` | UMD（无外部依赖） | 浏览器 `window.SRData` / Node `module.exports` / AMD 只读查询 |

---

## 4. 轻 Hub 共享协议、安全基线与性能约定

### 4.1 必须实现的 4 项基础能力
所有应用内置轻量 Hub 协议（严禁塞入 OCR 引擎、UI 框架或游戏数据副本），统一实现以下 4 项能力：

1. **目录定位与分包状态检测**：按第 2.1 节解析 `<dataRoot>` 与 `<dataDir>`，检查本地 `manifest.json` 的 `packs` **并核验对应磁盘目录非空**。
2. **底库读取与降级链**：
   - 优先读取 `<dataRoot>/data/`（或环境变量 `STARRAIL_DATA_DIR`）。
   - 若本机存在活跃 `StarRailMagicData` 服务（查 `services.json`），业务模块亦可通过其只读 HTTP 端点兜底获取。
   - **缺 `art-hd`**：视觉图鉴正常启动，立绘自动回退 `icons-common` 128×128 图标占位，显示可关闭轻提示横幅。
   - **缺 `core-meta`**：不得白屏或崩溃，展示引导页显示当前 `<dataRoot>/data/` 路径，并引导通过 `StarRailToolbox` 下载基础数据包或重新指定共享目录。
3. **共享用户存档前向无损原子读写（带乐观锁 `rev`）**：
   - 所有写入均采用「读旧文件 → **前向无损合并（保留未知顶层域与未知子字段，严禁白名单整块覆盖）** → 写临时文件 → 原子 `os.replace`」。
   - **`user/inventory.json`**（`schema: "starrail-inventory-v1"`，开拓力上限按游戏现行 **300** 对齐）：
     ```json
     {
       "schema": "starrail-inventory-v1",
       "rev": 12,
       "updatedAt": "2026-12-02T08:00:00Z",
       "source": "ocr",
       "items": { "110111": 45 },
       "stamina": {
         "power": 180,
         "powerMax": 300,
         "reservedPower": 1200,
         "fuel": 12,
         "fuelPowerValue": 720,
         "totalAvailablePower": 2100,
         "stellarJade": 16000
       }
     }
     ```
     > **兼容与扩展约定**：读取方应同时兼容旧别名 `current`→`power`、`max`→`powerMax`、`reserve`→`reservedPower`；写入方必须保留 `stamina` 内的扩展字段（如 `fuel`、`stellarJade`）以及顶层未来扩展域（如 `characters`、`lightCones`、`relics`）。
   - **`user/farm_plan.json`**（`schema: "starrail-farm-plan-v1"`，跨模块刷取计划契约，由 `StarRailCalc` 产出、`StarRailRunner` 消费）：
     ```json
     {
       "schema": "starrail-farm-plan-v1",
       "rev": 3,
       "updatedAt": "2026-12-02T08:05:00Z",
       "source": "calc",
       "rows": [
         { "domainType": "calyx_crimson", "domainId": "calyx_nihility_penacony", "itemId": "110223", "runs": 18, "priority": 1 }
       ]
     }
     ```
4. **运行时服务发现（`services.json`）**：
   - 模块启动本地 HTTP 服务后注册到 `<dataRoot>/services.json`，退出时注销；调用方须先校验 PID 存活或 `/api/status` 探活：
     ```json
     {
       "toolbox":   { "url": "http://127.0.0.1:8730", "pid": 10001, "version": "0.1.0" },
       "magicdata": { "url": "http://127.0.0.1:8731", "pid": 12345, "version": "1.4.1" },
       "calc":      { "url": "http://127.0.0.1:8732", "pid": 23456, "version": "1.3.1" },
       "ocr":       { "url": "http://127.0.0.1:8733", "pid": 34567, "version": "0.2.0" },
       "runner":    { "url": "http://127.0.0.1:8734", "pid": 45678, "version": "0.1.0" }
     }
     ```

### 4.2 `--uac-admin` 模式下本地写接口安全基线
因生态桌面端统一以管理员权限运行（`--uac-admin`），所有具有文件写入、外部配置修改或进程拉起副作用的本地 `POST` / `PUT` / `DELETE` 接口（尤其是 `StarRailRunner`、`StarRailToolbox` 等）须满足：
1. **严格仅绑定回环地址**：HTTP 服务仅监听 `127.0.0.1`，严禁监听 `0.0.0.0`。
2. **校验 `Host` 与 `Origin` / `Referer`**：拒绝非 `127.0.0.1:<port>` / `localhost:<port>` 的 `Host`（防 DNS Rebinding）；若请求携带 `Origin`，仅放行自身源与 `http://127.0.0.1:8730`（Toolbox 宿主 iframe），拦截任何公网网页发起的跨站 CSRF。
3. **强制 `Content-Type: application/json`**（避免浏览器简单表单无预检提交），高危执行接口（如修改外部 YAML、拉起外部程序）建议叠加同源随机会话令牌（由页面 HTML 注入，确保 Toolbox iframe 同源内嵌正常携带）。

### 4.3 Windows 本地探活与冷启动性能约定
1. **先查内核监听表，禁止盲连未开启端口**：批量探活前**必须**通过 `iphlpapi.GetTcpTable` 一次性获取本机 `LISTEN` 端口集合（耗时 < 1 ms），仅对确已监听的端口发起 HTTP 请求（若受限沙箱返回非 0 错误码，再平滑降级为直接探测）。
2. **本地回环请求强制绕过系统代理**：访问 `127.0.0.1` / `localhost` 必须显式使用 `ProxyHandler({})`，避免 Clash/v2ray 等系统代理造成延迟或 502 劫持。
3. **单实例毫秒级唤醒**：优先通过 Win32 `FindWindowW` 按窗口标题前置已有实例，其次查 `services.json` 校验 PID，避免启动阶段全端口阻塞扫描。
4. **首屏非阻塞渲染**：桌面前端严禁将远端网络请求（镜像测速、Release 查询）阻塞在首屏初始化链路中，必须先渲染本地状态，后台延迟异步刷新。

### 4.4 `StarRailMagicData` 本地 HTTP 稳定契约（默认 `127.0.0.1:8731`）
| 端点 | 方法 | 用途 |
|---|---|---|
| `/manifest.json`, `/data.json`, `/data.js`, `/trace-data.js`, `/srdata.js` | `GET` | 优先映射 `<dataRoot>/data/` 提供只读底库（带 `ETag`） |
| `/assets/{icon,image,bg}/*` | `GET` | 优先映射 `<dataRoot>/data/assets/`（`ETag` + 缓存头） |
| `/api/status` / `/api/hub/status` | `GET` | 服务存活探针、应用版本与三层底库就绪状态 |
| `/api/hub/data-root` | `POST` | 切换 `<dataRoot>` 并同步更新 `bootstrap.json` |
| `/api/inventory` / `/api/inventory/clear` | `GET` / `POST` | 共享背包材料与体力读写（透传 `<dataRoot>/user/inventory.json`） |
| `/api/app/*` | `GET` / `POST` | MagicData 应用本体版本检查、更新与回滚 |

> **通用探活约定**：生态内所有桌面子模块均须提供 `GET /api/status` 并返回 JSON（至少包含 `ok` 或 `status` 与 `version` 字段）。

---

## 5. Toolbox 内嵌宿主与模块图标协议

### 5.1 独立子进程隔离 + 多标签页内嵌协议
`StarRailToolbox` 支持两种打开模式（配置项 `defaultOpenMode: "embedded" | "window"`，存于 `<dataRoot>/cache/toolbox/settings.json`）：
- **内嵌标签模式（默认）**：Toolbox 以无窗口模式（`--no-gui`）拉起目标模块的**独立操作系统子进程**，待其本地 HTTP 服务就绪后，在顶部多标签栏以 `<iframe src="http://127.0.0.1:<port>/?embedded=1">` 承载显示。工具栏提供刷新（`↻`）与弹出独立窗口（`↗ 独立窗口`），关闭标签页或退出 Toolbox 时自动回收托管子进程。
- **独立窗口模式**：直接以独立进程拉起目标模块自带的 `pywebview` 独立窗口。

**支持内嵌的子模块须满足以下 4 项约定**：
1. **支持 `--no-gui` 启动参数**：仅启动本地 HTTP 服务并注册 `services.json`，不创建原生窗口，收到终止信号（`SIGTERM` / `terminate`）时优雅退出。
2. **嵌入态隐藏自定义标题栏**：前端检测 `new URLSearchParams(location.search).get('embedded') === '1' || window.self !== window.top`，若为真则给 `document.documentElement` 添加 `sr-embedded` 类，通过 CSS 隐藏自身品牌标题、拖拽区与最小化/最大化/关闭按钮。
3. **严禁强依赖 `window.pywebview`（关键）**：在 `--no-gui` + `iframe` 模式下前端**不存在** `window.pywebview` 对象。诸如「选择 `<dataRoot>`」「选择外部工具目录」等系统文件/目录弹窗，必须由模块本地 HTTP 后端接口弹出原生对话框（或配合路径输入框 + 自动探测），绝不得直接假设 `window.pywebview` 存在。
4. **注册声明**：在 `module.json` 或 Toolbox 注册表中声明 `"supportsEmbed": true`。

### 5.2 模块应用图标发现规范
Toolbox 的启动台与商店列表（`/api/modules/<id>/icon`）按以下优先级自动发现模块图标：
1. `module.json` 中显式声明的 `"icon"` 相对路径（如 `"web/assets/app.svg"` 或 `"assets/app.svg"`）
2. 模块目录内标准约定路径（优先 `svg`，其次 `png`、`ico`）：
   - `web/assets/app.{svg,png,ico}`
   - `assets/app.{svg,png,ico}`
   - `_internal/web/assets/app.{svg,png,ico}`
   - `web/app.{svg,png,ico}`
   - `app.{svg,png,ico}`
3. 若均不存在，由 Toolbox 回退至内置分类 SVG 图标。

---

## 6. `StarRailToolbox` 注册表与 `module.json` 字段对照（v2）

### 6.1 字段对照表（统一使用 `requires` / `optional`，正式废止旧字段 `dataPacks`）

| 字段 | 所在位置 | 必填 | 说明 |
|---|---|---|---|
| `id` | `registry.json` & `module.json` | 必填 | 唯一小写模块标识（`magicdata` / `calc` / `ocr` / `runner`） |
| `dirName` | `registry.json` | 必填 | 标准安装目录名（无连字符 PascalCase，与仓库名一致） |
| `aliases` | `registry.json` | 可选 | 历史目录名兼容列表（如 `["StarRail-MagicData", "StarRail MagicData"]`） |
| `name` | 两者 | 必填 | 简体中文展示名称 |
| `repo` | `registry.json` | 必填 | GitHub `owner/repo`（如 `MingShengZouZu/StarRailCalc`） |
| `type` | 两者 | 必填 | `"standalone-app"` 或 `"data-pack"` |
| `port` | 两者 | 必填（应用） | 默认本地 HTTP 端口（`8730`~`8734`） |
| `supportsEmbed` | 两者 | 可选 | 是否支持 `--no-gui` + iframe 内嵌（默认 `false`） |
| `requires` | 两者 | 必填 | 强依赖的 `StarRailCore` 分包列表（如 `["core-meta", "icons-common"]`；可为空数组 `[]`） |
| `optional` | 两者 | 可选 | 可选增强依赖（底库分包如 `"core-meta"` 或能力标识如 `"inventory.scan"`） |
| `provides` | 两者 | 可选 | 向生态提供的能力标识（如 OCR 的 `["inventory.scan", "stamina.scan"]`） |
| `exe` / `defaultExe` | `module.json` / `registry.json` | 推荐 | 启动可执行文件名；**Toolbox 优先读取模块根目录 `module.json` 的 `exe` 字段**，各仓库 EXE 名尽量与 `dirName` 一致（如 `StarRailOCR.exe`） |
| `icon` | `module.json` | 可选 | 应用图标相对路径（如 `"web/assets/app.svg"` 或 `"assets/app.svg"`） |
| `assetPattern` / `patchPattern` / `checksumPattern` | `registry.json` | 必填（应用） | Release 完整包、增量补丁包与 `.sha256` 匹配通配符 |
| `category` / `detectFiles` / `maxSizeMB` / `mirrors` | `registry.json` | 可选 | 分类标签、安装完整性探测文件、体积上限与独立镜像覆盖 |

### 6.2 标准注册表示例（`schema: "starrail-toolbox-registry-v2"`）
```json
{
  "schema": "starrail-toolbox-registry-v2",
  "coreData": {
    "repo": "MingShengZouZu/StarRailCore",
    "manifestAsset": "manifest.json",
    "mirrors": ["https://ghfast.top/", "https://ghproxy.net/", ""]
  },
  "modules": [
    {
      "id": "magicdata",
      "dirName": "StarRailMagicData",
      "aliases": ["StarRail-MagicData", "StarRail MagicData"],
      "name": "StarRailMagicData（视觉图鉴）",
      "repo": "MingShengZouZu/StarRailMagicData",
      "type": "standalone-app",
      "supportsEmbed": true,
      "port": 8731,
      "defaultExe": "StarRailMagicData.exe",
      "requires": ["core-meta", "icons-common", "art-hd"],
      "assetPattern": "StarRailMagicData-*-release.zip",
      "patchPattern": "StarRailMagicData-*-app-patch.zip",
      "checksumPattern": "*.sha256"
    },
    {
      "id": "calc",
      "dirName": "StarRailCalc",
      "aliases": ["StarRail-Calc"],
      "name": "StarRailCalc（养成计算器）",
      "repo": "MingShengZouZu/StarRailCalc",
      "type": "standalone-app",
      "supportsEmbed": true,
      "port": 8732,
      "defaultExe": "StarRailCalc.exe",
      "requires": ["core-meta", "icons-common"],
      "optional": ["inventory.scan", "stamina.scan"],
      "assetPattern": "StarRailCalc-*-release.zip",
      "patchPattern": "StarRailCalc-*-app-patch.zip",
      "checksumPattern": "*.sha256"
    },
    {
      "id": "ocr",
      "dirName": "StarRailOCR",
      "aliases": ["StarRail-OCR"],
      "name": "StarRailOCR（背包与开拓力识别）",
      "repo": "MingShengZouZu/StarRailOCR",
      "type": "standalone-app",
      "supportsEmbed": true,
      "port": 8733,
      "defaultExe": "StarRailOCR.exe",
      "requires": [],
      "optional": ["core-meta"],
      "provides": ["inventory.scan", "stamina.scan"],
      "assetPattern": "StarRailOCR-*-release.zip",
      "patchPattern": "StarRailOCR-*-app-patch.zip",
      "checksumPattern": "*.sha256"
    },
    {
      "id": "runner",
      "dirName": "StarRailRunner",
      "aliases": ["StarRail-Runner"],
      "name": "StarRailRunner（刷本执行器）",
      "repo": "MingShengZouZu/StarRailRunner",
      "type": "standalone-app",
      "supportsEmbed": true,
      "port": 8734,
      "defaultExe": "StarRailRunner.exe",
      "requires": ["core-meta", "icons-common"],
      "assetPattern": "StarRailRunner-*-release.zip",
      "patchPattern": "StarRailRunner-*-app-patch.zip",
      "checksumPattern": "*.sha256"
    }
  ]
}
```

**强制保护规则**：
- 安装/覆盖/卸载目标目录前，若检测到目录内存在 `.git`（开发态源码仓），**必须拒绝操作并给出明确提示**。
- 下载与安装必须支持多镜像源回退、`Range` 断点续传、SHA256 校验与原子解压回滚。
- 所有模块以独立操作系统子进程（`subprocess.Popen`）运行，崩溃与运行时环境彻底隔离。

---

## 7. 打包与发版规范

### 7.1 桌面应用仓（双包齐发 + SHA256 + Windows 公共底座）
所有桌面应用（`StarRailMagicData`、`StarRailCalc`、`StarRailOCR`、`StarRailRunner`、`StarRailToolbox`）发正式 Release 时：
1. **双包齐发 + 校验文件**：同时上传完整绿色发行包（`<DirName>-<ver>-release.zip`，含 `--onedir` 完整运行时与 `<DirName>.exe`）与轻量增量补丁包（`<DirName>-<ver>-app-patch.zip`，< 1 MB，仅更新程序本体，绝不覆盖用户数据/存档/底库素材），并同步上传对应 `.sha256` 校验文件。
2. **PyInstaller + pywebview 统一底座**：
   - `--onedir` 零解压秒开 + 同级 `<exe>.config` 开启 `<loadFromRemoteSources enabled="true"/>`（防 `Zone.Identifier` 触发 `.NET 0x80131515`）。
   - 初始化 `pywebview` 前将 `pythonnet/runtime` 镜像至纯 ASCII 路径 `%LOCALAPPDATA%\StarRailHub\pythonnet_rt`，兼容中文路径。
   - 统一启用 `--uac-admin`，Toolbox 拉起子模块时自动继承权限，全程仅一次 UAC 确认。

### 7.2 `StarRailCore` 纯数据仓（三层分包 + 独立清单）
- 仅通过 `scripts/pack.py`（内置 `validate.py` 55 项门禁）生成并发布 `core-meta.zip`、`icons-common.zip`、`art-hd.zip`（均附 `.sha256`）与独立 `manifest.json`，不产出 EXE 或补丁包。

---

## 8. 统一视觉与设计语言规范（StarRailHub Design System v1）

为确保全生态所有桌面子模块在独立运行与 Toolbox 多标签页内嵌切换时具备高度一致的“全家桶”观感，统一以**「星穹黑金智库 / 列车终端（Astral Express Data Bank）」**作为基准视觉语言。

### 8.1 标准色彩与 CSS Token（`--sr-*`）
所有前端模块必须在 `:root` 中定义并优先使用以下标准变量（旧模块可保留原有变量别名映射到 `--sr-*`，逐步收敛；禁止各模块自行切换主强调色导致蓝紫/金黑分裂）。

> **Token 参考模板**：`StarRailCore` 仓库提供独立的纯参考样式文件 [docs/sr-tokens.css](sr-tokens.css) 供各前端仓直接拷贝或校验对齐，避免手抄色值漂移；该文件仅存于源码仓 `docs/`，**不打入 `core-meta.zip`** 运行态数据包。

```css
:root {
  color-scheme: dark;

  /* 1. 底色与层次（深空黑曜石系） */
  --sr-bg: #080b14;                      /* 页面与 WebView2 初始底色（BG_COLOR 同步为此值） */
  --sr-bg-2: #0e1320;                    /* 次级背景 / 侧边栏 / 弹窗底 */
  --sr-surface: rgba(15, 20, 33, 0.84);  /* 标准卡片与面板底 */
  --sr-surface-hi: rgba(22, 28, 46, 0.92); /* 悬停 / 抬升态卡片底 */

  /* 2. 描边与分割线（香槟金微光系） */
  --sr-line: rgba(228, 195, 120, 0.16);      /* 常规边框与分割线 */
  --sr-line-strong: rgba(228, 195, 120, 0.42); /* 悬停 / 聚焦 / 选中边框 */

  /* 3. 文字层级 */
  --sr-txt: #edf0f7;                     /* 主正文与标题 */
  --sr-txt-2: #c6cfdf;                   /* 次要说明文案 */
  --sr-dim: #8f9bb2;                     /* 弱提示 / 标签 / 占位符 */

  /* 4. 品牌主色与辅助色（全生态统一以星穹香槟金为主强调色） */
  --sr-gold: #e4c378;                    /* 品牌主色、选中态、主操作强调 */
  --sr-gold-hi: #f6e0a2;                 /* 金色高光文字 / 悬停态 */
  --sr-gold-soft: rgba(228, 195, 120, 0.14); /* 金色柔和底色 */
  --sr-tech: #6ea8fe;                    /* 科技蓝辅助色（进度条 / 信息提示 / 次级链接） */
  --sr-tech-soft: rgba(110, 168, 254, 0.14);

  /* 5. 语义状态色（全生态统一） */
  --sr-ok: #34d399;
  --sr-ok-soft: rgba(52, 211, 153, 0.14);
  --sr-warn: #f5b95b;
  --sr-warn-soft: rgba(245, 185, 91, 0.14);
  --sr-danger: #ef6f7c;
  --sr-danger-soft: rgba(239, 111, 124, 0.14);

  /* 6. 稀有度色（角色 / 光锥 / 材料 / 遗器统一） */
  --sr-r5: #e0b45c;
  --sr-r4: #b07fe0;
  --sr-r3: #5a9fd4;
  --sr-r2: #6cbb8a;
  --sr-r1: #8a8f99;

  /* 7. 圆角与动效基准 */
  --sr-radius: 12px;                     /* 面板 / 卡片 */
  --sr-radius-sm: 8px;                   /* 按钮 / 输入框 / 下拉 */
  --sr-radius-pill: 999px;               /* 徽章 / 筛选胶囊 */
  --sr-ease-out: cubic-bezier(0.22, 1, 0.36, 1);
  --sr-ease-std: cubic-bezier(0.4, 0, 0.2, 1);
  --sr-dur-fast: 150ms;
  --sr-dur-mid: 240ms;
  --sr-dur-slow: 360ms;
}
```

- **背景氛围层**：允许在 `--sr-bg` 之上叠加极淡的金色/科技蓝径向光晕与 `48px` 星轨微网格（`rgba(228, 195, 120, 0.028)`），可选引用 `StarRailCore` 提供的 `assets/bg/starfield.png`。
- **WebView2 原生窗口底色**：所有桌面应用在 `webview.create_window(..., background_color="#080b14")` 中统一使用 `#080b14`，避免冷启动或切页时出现色差闪烁。

### 8.2 字体与排版规范
- **统一字体栈**：
  ```css
  font-family: "HarmonyOS Sans SC", "PingFang SC", "Microsoft YaHei", system-ui, sans-serif;
  ```
- **等宽数字（强制）**：所有面板属性、养成材料数量、体力计时、版本号、端口号、百分比进度条必须声明 `font-variant-numeric: tabular-nums;`，确保数值刷新或切换时不发生水平抖动。
- **正文字号基准**：桌面正文 `14px ~ 15px`（行高 `1.55 ~ 1.6`），弱提示与徽章 `12px ~ 12.5px`，模块主标题 `17px ~ 18px`。

### 8.3 窗口外壳、顶栏与内嵌态一致性
1. **无边框桌面窗口外框**：独立窗口态（`body.desktop-frameless`）统一保留 `1px` 细金内描边（`box-shadow: inset 0 0 0 1px rgba(228, 195, 120, 0.18)`）。
2. **顶栏与导航高度（按窗口形态分级）**：
   - **Toolbox 多标签宿主顶栏**：`42px ~ 44px`（紧凑资源管理器式标签栏，最大化内嵌模块垂直可视面积）。
   - **独立应用 · 紧凑无主导航型**（如 `StarRailCalc`、`StarRailOCR`、`StarRailRunner`）：`44px ~ 48px`。
   - **独立应用 · 宽窗主导航/搜索型**（如 `StarRailMagicData`）：`52px ~ 56px`。
   - 顶栏统一采用毛玻璃底 `rgba(8, 11, 20, 0.86)` + `backdrop-filter: blur(14px)` 与星金微光底线；右侧窗控按钮统一 `32px × 28px`、圆角 `6px`，关闭键悬停红底白字（`rgba(239, 111, 124, 0.85)`）。
   - **Toolbox 内嵌态（`html.sr-embedded`）**：隐藏自身品牌标题、拖拽区与窗口控制键；若模块自带二级导航栏，统一收紧至 `44px` 高度并左对齐，且不得强依赖 `window.pywebview`。
3. **布局防抖与滚动条**：
   - 必须声明 `html { scrollbar-gutter: stable; overflow-x: clip; }`，防止筛选/切页导致滚动条显隐引发页面横跳。
   - 统一使用暗色细滚动条（宽 `7px`，轨道透明，滑块 `rgba(228, 195, 120, 0.22)`，悬停 `rgba(228, 195, 120, 0.44)`）。

### 8.4 核心控件层级与动效准则
- **按钮三层级**：
  - **主按钮（Primary）**：香槟金渐变底（`linear-gradient(180deg, #f3d68f, #d7ae5a)`）+ 深色字 `#14120c`（用于「启动 / 确认 / 立即更新 / 开始扫描」）。
  - **次按钮（Secondary）**：`rgba(15, 20, 33, 0.82)` 半透明底 + `1px solid var(--sr-line)`，悬停提亮描边至 `var(--sr-line-strong)`。
  - **危险按钮（Danger）**：`var(--sr-danger-soft)` 底 + `rgba(239, 111, 124, 0.4)` 描边 + `#ffd5d9` 文字（用于「卸载 / 清空 / 强制停止」）。
- **GPU 合成动效与无障碍**：
  - 交互动画优先仅操作 `transform` 与 `opacity`，严禁在高频筛选列表或大网格上做触发回流的宽高过渡动画。
  - 所有模块必须尊重 `@media (prefers-reduced-motion: reduce)`，关闭非必要装饰动画。

### 8.5 全家桶应用图标规范
- 所有桌面模块在 `web/assets/app.svg` 或 `assets/app.svg`（以 `module.json` 的 `icon` 字段声明为准，同步提供 Windows 打包用 `app.ico`）提供同构风格图标：
  - **底板**：圆角矩形（半径约 `22%`），深空黑曜石渐变底（`#171e32` → `#090d18`）+ 细香槟金描边（`#e4c378`）。
  - **前景符号**：采用香槟星轨金（`#e4c378` / `#f6e0a2`）配少量科技蓝高光（`#6ea8fe`）绘制各模块专属几何徽记，保证在 Toolbox 启动台与 Windows 任务栏中呈现统一家族辨识度。

---

## 9. GitHub 仓库主页（README / About / Release）统一规范

### 9.1 语言、命名与隐私底线
1. **统一简体中文**：所有仓库的 About 简介、`README.md` 与 GitHub Release 正文统一使用**简体中文**。
2. **命名对齐第 0 节**：统一使用无连字符 PascalCase（`StarRailHub`、`StarRailCore`、`StarRailToolbox`、`StarRailMagicData`、`StarRailCalc`、`StarRailOCR`、`StarRailRunner`），不得在新建或修订文案中使用已淘汰旧名。
3. **零隐私泄露**：严禁在 README、截图、示例配置或 Release 中暴露本机用户名、开发者个人目录或私网代理配置；示例路径统一写作 `<dataRoot>`、`D:\StarRailHubData` 或 `%LOCALAPPDATA%\StarRailHub`。

### 9.2 仓库 About 与 Topics 规范
- **About 简介标准句式**：
  `【StarRailHub 生态】<一句话核心定位> —— <核心能力/亮点>（<架构特征>）`
- **Topics 必选公共标签**：`starrail`、`honkai-star-rail`、`starrailhub`（再补充 2~4 个模块专属标签，如 `dataset`、`encyclopedia`、`calculator`、`ocr`、`runner`、`toolbox`）。

### 9.3 `README.md` 标准 7 段结构
各仓库 `README.md` 保持一致的信息层级与阅读顺序：

1. **标题与徽章区**：中英文模块名 + Badges（Latest Release、Windows/Platform、License、CI）+ 一句话产品定位。
2. **视觉预览 / 数据概览**：
   - **桌面应用仓**：放 1~3 张当前大版本的最新无边框暗色界面截图（存于 `docs/screenshots/`，大版本改版必须同步更新，严禁保留过期截图）。
   - **纯数据仓（`StarRailCore`）**：改为展示当前数据统计表（角色/光锥/材料/遗器数量）与三层分包体积说明表。
3. **StarRailHub 生态全家桶导航**：
   - 统一附精简生态分工说明与**生态仓库互联表**（列出 `StarRailCore`、`StarRailToolbox`、`StarRailMagicData`、`StarRailCalc`、`StarRailOCR`、`StarRailRunner` 的仓库链接、职责与默认端口，并将当前仓库加粗标注）。
   - **防死链约定**：尚未公开建仓的模块先用纯文本占位（标注「即将公开」），待仓库正式公开后再补超链接，避免 README 出现 404。
4. **核心功能与边界**：3~5 条精炼功能点，明确说明“做什么”与“不做什么”。
5. **快速开始（面向普通用户）**：
   - **桌面应用仓**：优先推荐通过 `StarRailToolbox` 一键安装与同步 `StarRailCore` 底库；同时给出独立下载 `<DirName>-*-release.zip` 解压双击 EXE 运行的步骤与 `<dataRoot>` 首次引导说明。
   - **纯数据仓（`StarRailCore`）**：明确说明普通用户无需手动下载，由 `StarRailToolbox` 按模块 `requires` 自动拉取并校验落盘至 `<dataRoot>/data/`；同时给出开发者本地同步命令（`python scripts/pack.py --install-local`）。
6. **开发、测试与打包**：精简目录树 + 本地启动、自动化测试与打包命令。
7. **免责与开源协议**：声明游戏美术与文本版权归属米哈游（HoYoverse），本项目仅作非商业工具与数据展示，附上游致谢与 License 链接。

### 9.4 GitHub Release 发布页标准格式
- **标题格式**：`v<x.y.z> — <一句简体中文核心摘要>`
- **正文骨架**：
  1. `## 核心更新`（面向用户的可见变化）
  2. `## 修复与优化`（问题修复、性能与契约对齐）
  3. `## 发行资产说明`（表格明确区分完整包、增量补丁包与 `.sha256`；纯数据仓列出 7 个标准资产）
  4. `## 升级与生态说明`（标注最低兼容 `StarRailCore` schema 或 `CONTRACT.md` 版本）

---

## 修订记录

- **v2.3（2026-12-02）**：
  - **全生态命名统一为无连字符 PascalCase**（`StarRailCore` / `StarRailToolbox` / `StarRailMagicData` / `StarRailCalc` / `StarRailOCR` / `StarRailRunner`），旧带连字符名归入 `aliases` 过渡兼容。
  - **正式纳入 `StarRailRunner`（`:8734`）**，并在 `<dataRoot>/user/` 预留跨模块刷取计划契约 `farm_plan.json`（`starrail-farm-plan-v1`）。
  - **修复 Toolbox 部分分包覆盖 `manifest.json` 的隐性坑**（§3.3 强制增量合并写入本地 `packs` 并核验目录非空）。
  - **对齐 `inventory.json` 实装 `stamina` 字段**（开拓力上限 300、`power`/`powerMax`/`reservedPower`/`fuel`/`stellarJade`）并确立前向无损合并原则。
  - **调整 `StarRailOCR` 注册表依赖**为 `requires: []`、`optional: ["core-meta"]`；补充 `registry.json` 与 `module.json` 完整字段对照，废止旧字段 `dataPacks`，确立 EXE 命名与 `exe` 字段优先级。
  - **补齐安全与边界约定**：新增 `--uac-admin` 本地写接口安全基线（§4.2）、内嵌态严禁强依赖 `window.pywebview`（§5.1）、视图渲染脚本不进 `StarRailCore`（§1/§3.1）、顶栏高度三档分级（§8.3）、图标路径对齐（§8.5）及 README 生态表未公开仓库防死链（§9.3）。
- **v2.2.1（2026-12-02）**：新增单点维护约定、`docs/sr-tokens.css` 参考模板与纯数据仓「快速开始」规范。
- **v2.2（2026-12-02）**：新增第 8 节统一视觉设计语言（StarRailHub Design System v1）与第 9 节 GitHub 仓库主页统一规范。
- **v2.1（2026-12-02）**：合并 Toolbox 生态规范，引入第 0 节命名总表、`StarRailOCR`、多标签内嵌宿主协议与 Windows 探活冷启动规范。
- **v2.0（2026-12-01）**：正式拆分 0 号纯数据底库 `StarRailCore`，确立三层按需分包模型与 `starrail-core-v1` 清单格式。
- **v1.0（2026-11-28）**：初始版本，确立单向解耦架构、`bootstrap.json` 共享目录规范与双包发版约定。
